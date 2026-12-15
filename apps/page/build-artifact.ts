import { fileURLToPath } from 'node:url';

const root = new URL('./', import.meta.url);

const result = await Bun.build({
  entrypoints: [fileURLToPath(new URL('./src/home.tsx', root))],
  target: 'browser',
  minify: true,
  define: {
    'process.env.NODE_ENV': JSON.stringify('production'),
    'import.meta.url': JSON.stringify('about:blank')
  },
  plugins: [
    {
      name: 'inline-wasm',
      setup(build) {
        build.onLoad({ filter: /\.wasm$/ }, async ({ path }) => {
          const bytes = await Bun.file(path).bytes();
          const base64 = Buffer.from(bytes).toString('base64');

          return {
            contents: `export default await WebAssembly.compile(Uint8Array.from(atob(${JSON.stringify(base64)}), character => character.charCodeAt(0)));`,
            loader: 'js'
          };
        });
      }
    }
  ]
});

if (!result.success) {
  throw new AggregateError(result.logs, 'Artifact bundle failed');
}

const bundle = result.outputs.find((output) => output.kind === 'entry-point');

if (!bundle) {
  throw new Error('Artifact entry point not found');
}

const script = await bundle.text();

// GitHub's HTML viewer preserves event handlers but does not execute script tags.
const startPreview = `this.disabled = true; (async () => {
${script}
document.getElementById('artifact-status').textContent = 'Preview ready: JavaScript and WebAssembly loaded.';
this.remove();
})().catch(error => {
document.getElementById('artifact-status').textContent = 'Preview failed: ' + error.message;
this.disabled = false;
});`;

const html = await new HTMLRewriter()
  .on('link[rel="manifest"], link[rel="icon"]', {
    element(element) {
      element.remove();
    }
  })
  .on('script[src="./home.js"]', {
    element(element) {
      element.remove();
    }
  })
  .on('body', {
    element(element) {
      element.prepend(
        `<p id="artifact-status" role="status">Start the interactive preview to load the embedded WebAssembly train renderer.</p>
<button type="button" onclick="${Bun.escapeHTML(startPreview)}">Start interactive preview</button>`,
        { html: true }
      );
    }
  })
  .transform(new Response(Bun.file(new URL('./lib/index.html', root))))
  .text();

const output = new URL('./lib/site-preview.html', root);

await Bun.write(output, html);

console.log(`Built self-contained PR preview: ${fileURLToPath(output)}`);
