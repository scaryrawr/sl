# SL: キータイプ矯正ソフト

むかしにも投稿された冗談ソフトの sl の豪華版です。アイデアは借り物ですが、プログラム自体は私のオリジナルです。いまさらながら若干アップデートしました。a,l,F,c オプションが有効です。機能は実行して確かめてください。

同期出力に対応した端末では、アニメーションの再描画をフレーム単位で表示します。

Copyright 1993,1998,2014 Toyoda Masashi (mtoyoda@acm.org)

## 開発

[Nix](https://nixos.org/download/)（Determinate
Nix を含む）がインストールされている場合は、ロックされた開発環境を使用できます。

```sh
nix develop
bun install --frozen-lockfile
```

flake は Rust（rustfmt、Clippy、rust-analyzer、ソースを含む）、Bun、Node.js 22、Blood 0.0.19、LLVM/lld（`wasm-ld`）、Zig
0.16、Git、GitHub CLI、C コンパイラーを提供します。Apple Silicon macOS と x86-64/ARM64
Linux に対応し、Windows では WSL または devcontainer を使用できます。通常の Nix では設定に
`experimental-features = nix-command flakes` を追加してください。シェルに入らず実行する場合は
`nix develop --command bun run build` を使用します。ツールチェーンを更新するときは `flake.lock`
の変更をコミットし、Bun を `packageManager` と揃えてください。

ネイティブの Rust ビルドだけなら、Nixpkgs の `cargo` と `rustc` がシンプルです。SL では
[rust-overlay](https://github.com/oxalica/rust-overlay)
を使って、ロックされた Rust ツールチェーンを提供します。ネイティブとブラウザーのレンダラー ビルドには、`PATH` 上の Blood
0.0.19 と `wasm-ld` が必要です。Rust のレンダラーやブラウザーのフォールバックはありません。

[Fedora devcontainer](.devcontainer/README.md)
は同じ flake を使用し、ネイティブの RPM ビルドツールも含みます。lint・Web サイトの CI も `nix develop`
を使用します。リリース用ビルドは `/nix/store` に依存しないように各プラットフォームのツールチェーンを維持します。

### Nix を使用しない場合

組み込みフォーマッターを使うため、指定バージョンの Bun 1.4.4 を使用してください。`bun run format` で整形し、
`bun run lint` で型情報と React Hooks のチェックを含む Oxlint を実行します。

Web サイトをビルドする前に、JavaScript の依存関係をインストールしてください。

```sh
bun install
```

ネイティブとブラウザーのレンダラー ビルドには、`PATH` 上の Blood 0.0.19 と `wasm-ld`
が必要です。Nix 環境ではこれらも提供されます。ビルドや開発用スクリプトは、これらが足りない場合にセットアップの案内を表示します。

`bun run build` は、ホームページの説明と各列車へのリンクを HTML として `apps/page/lib/`
に生成します。ブラウザーで JavaScript が必要なのは、デモの操作とターミナルのアニメーションだけです。`bun run dev`
はソースの変更に合わせて HTML を再生成します。

### CI ビルド

GitHub
Actions では 4 つのビルドジョブを実行します。1 台の Ubuntu ランナーで amd64 と arm64 の Debian パッケージを作成し、Linux ネイティブのデバッグ版とリリース版の動作を確認します。ARM64 バイナリはクロスコンパイルのみで、実行はしません。別の Ubuntu ジョブで Apple
Silicon 向けの macOS バイナリをデバッグ版とリリース版の両方でクロスコンパイルしますが、実行による動作確認は行いません。Fedora
RPM の検証と Web サイトのビルドは、それぞれ別のジョブで実行します。Pages のデプロイとタグ付きリリースは、条件を満たす場合に追加のジョブで実行します。タグ付きリリースには Fedora、Ubuntu のビルド成功が必要ですが、macOS のクロスビルドは待ちません。

Linux の Cargo ビルドでは、チェックサムで固定した Blood ツールチェーンをインストールします。macOS 向けも Linux 上で Clang、LLVM の Darwin
libtool、cargo-zigbuild と macOS SDK を使用し、macOS ランナーは使用しません。Fedora/Copr では `sl.spec`
のソースに両方の Linux 向け Blood アーカイブを含め、ビルドルートのアーキテクチャに合わせて選択します。
