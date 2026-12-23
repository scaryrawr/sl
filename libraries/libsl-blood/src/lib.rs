//! Rust compatibility API over the shared Blood renderer.
//!
//! The CLI uses this crate's safe Rust API. The actual train frames and
//! animation state live in the Blood package under `blood/`.

mod blood {
    use std::marker::PhantomData;

    #[link(name = "sl_blood", kind = "static")]
    extern "C" {
        fn sl_train_new(style: u32, flags: u32) -> u64;
        fn sl_train_free(handle: u64);
        fn sl_train_reset(handle: u64) -> i32;
        fn sl_train_render(
            handle: u64,
            x: i32,
            columns: i32,
            lines: i32,
            names_ptr: *const u8,
            names_len: usize,
        ) -> i64;
        fn sl_train_copy(handle: u64, out_ptr: *mut u8, out_len: usize) -> i64;
    }

    /// The drawable area available to the train renderer.
    #[derive(Clone, Copy, Debug, Eq, PartialEq)]
    pub struct ScreenSize {
        pub columns: i32,
        pub lines: i32,
    }

    impl ScreenSize {
        pub const fn new(columns: i32, lines: i32) -> Self {
            Self { columns, lines }
        }
    }

    /// Options that control the train animation.
    #[derive(Clone, Copy, Debug, Eq, PartialEq)]
    pub struct TrainOptions {
        pub accident: bool,
        pub fly: bool,
        pub smoke: bool,
    }

    impl TrainOptions {
        pub const fn new(accident: bool, fly: bool, smoke: bool) -> Self {
            Self {
                accident,
                fly,
                smoke,
            }
        }
    }

    impl Default for TrainOptions {
        fn default() -> Self {
            Self::new(false, false, true)
        }
    }

    /// A destination for rendered text.
    pub trait RenderTarget {
        type Error;

        fn draw_str(&mut self, line: i32, column: i32, value: &str) -> Result<(), Self::Error>;
    }

    /// Errors that can stop train rendering.
    #[derive(Clone, Copy, Debug, Eq, PartialEq)]
    pub enum RenderError<TargetError> {
        Offscreen,
        Target(TargetError),
    }

    /// One animated train backed by a Blood-owned state handle.
    pub struct Train<T, U: RenderTarget> {
        handle: u64,
        marker: PhantomData<fn() -> (T, U)>,
    }

    impl<T: AsRef<str>, U: RenderTarget> Train<T, U> {
        fn new(style: u32, options: TrainOptions) -> Self {
            let flags = u32::from(options.accident)
                | (u32::from(options.fly) << 1)
                | (u32::from(options.smoke) << 2);
            // SAFETY: The arguments are plain C ABI values. A zero handle is
            // rejected rather than allowing later calls to use an invalid state.
            let handle = unsafe { sl_train_new(style, flags) };
            assert_ne!(handle, 0, "failed to allocate Blood train state");
            Self {
                handle,
                marker: PhantomData,
            }
        }

        /// Draw one frame using the current labels and screen size.
        pub fn render(
            &mut self,
            x: i32,
            names: &[T],
            screen: ScreenSize,
            target: &mut U,
        ) -> Result<(), RenderError<U::Error>> {
            let packed = pack_names(names);
            // SAFETY: `packed` remains alive for the call and its pointer/length
            // describe a valid byte slice. The output buffer is written only by
            // `sl_train_copy` after it has been allocated below.
            let wire_len = unsafe {
                sl_train_render(
                    self.handle,
                    x,
                    screen.columns,
                    screen.lines,
                    if packed.is_empty() {
                        std::ptr::null()
                    } else {
                        packed.as_ptr()
                    },
                    packed.len(),
                )
            };
            const OFFSCREEN: i64 = -4;
            if wire_len == OFFSCREEN {
                return Err(RenderError::Offscreen);
            }
            assert!(wire_len >= 0, "Blood render failed with status {wire_len}");
            let wire_len = wire_len as usize;
            let mut wire = vec![0u8; wire_len];
            // SAFETY: `wire` is writable for exactly `wire_len` bytes, or null
            // with length zero when the frame contains no draw operations.
            let copied = unsafe {
                sl_train_copy(
                    self.handle,
                    if wire.is_empty() {
                        std::ptr::null_mut()
                    } else {
                        wire.as_mut_ptr()
                    },
                    wire.len(),
                )
            };
            assert_eq!(copied, wire_len as i64, "Blood output copy failed");

            let mut at = 0usize;
            while at < wire.len() {
                assert!(wire.len() - at >= 12, "truncated Blood draw header");
                let y = i32::from_le_bytes(wire[at..at + 4].try_into().unwrap());
                let x = i32::from_le_bytes(wire[at + 4..at + 8].try_into().unwrap());
                let len = u32::from_le_bytes(wire[at + 8..at + 12].try_into().unwrap()) as usize;
                at += 12;
                assert!(len <= wire.len() - at, "truncated Blood draw text");
                let value =
                    std::str::from_utf8(&wire[at..at + len]).expect("Blood emitted invalid UTF-8");
                target.draw_str(y, x, value).map_err(RenderError::Target)?;
                at += len;
            }
            Ok(())
        }

        /// Start a fresh pass without rebuilding the train.
        pub fn reset(&mut self) {
            // SAFETY: The handle is owned by this train and remains live until Drop.
            let status = unsafe { sl_train_reset(self.handle) };
            assert_eq!(status, 0, "failed to reset Blood train state");
        }
    }

    impl<T, U: RenderTarget> Drop for Train<T, U> {
        fn drop(&mut self) {
            // SAFETY: Each successfully created handle is freed exactly once here.
            unsafe { sl_train_free(self.handle) }
        }
    }

    fn pack_names<T: AsRef<str>>(names: &[T]) -> Vec<u8> {
        let mut packed = Vec::new();
        for name in names {
            let bytes = name.as_ref().as_bytes();
            let len = u32::try_from(bytes.len()).expect("train car label exceeds u32 length");
            packed.extend_from_slice(&len.to_le_bytes());
            packed.extend_from_slice(bytes);
        }
        packed
    }

    /// Creates a D51 steam locomotive with its own animation state.
    pub fn create_d51<T: AsRef<str>, U: RenderTarget>(options: TrainOptions) -> Train<T, U> {
        Train::new(0, options)
    }

    /// Creates a C51 steam locomotive with its own animation state.
    pub fn create_c51<T: AsRef<str>, U: RenderTarget>(options: TrainOptions) -> Train<T, U> {
        Train::new(1, options)
    }

    /// Creates a small logo train with its own animation state.
    pub fn create_logo<T: AsRef<str>, U: RenderTarget>(options: TrainOptions) -> Train<T, U> {
        Train::new(2, options)
    }
}

pub use blood::*;
