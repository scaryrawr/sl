//! Passenger car text rendering utilities.
//!
//! Handles substituting a text label into the `{}` placeholder of a car sprite,
//! truncating graphemes when the text is too wide or too long for the buffer.

use core::{cmp::min, str};

use super::unicode_width::UnicodeWidthStr;
use unicode_segmentation::UnicodeSegmentation;

/// Marker a carriage sprite row uses to reserve the space its label will fill.
pub const LABEL_MARKER: &str = "{}";

/// Bytes left free at the end of the buffer for the null terminator `print_car` writes.
const NUL_TERMINATOR_BYTES: usize = 1;

/// Render a passenger car row with `text` substituted into the `{}` placeholder of `format`.
///
/// The rendered row is written into `buffer`, followed by a null terminator, and its byte
/// length is returned. If `text` is wider than `text_display_width` or longer than the
/// available buffer space, graphemes are trimmed from the end until it fits. Extra padding
/// spaces are added if the text is narrower than `text_display_width`.
///
/// # Arguments
///
/// * `buffer` – Output buffer (must be large enough to hold the result plus a null terminator).
/// * `format` – Car sprite row containing a single `{}` placeholder for the text.
/// * `text` – The label to render inside the car.
/// * `text_display_width` – Maximum display width (in character cells) for the text.
///
/// # Returns
///
/// The byte length of the rendered row (excluding the null terminator). Embedded NUL bytes
/// in `text` are preserved, so callers must slice `buffer[..len]` rather than scan for a
/// terminator.
pub fn print_car(buffer: &mut [u8], format: &str, text: &str, text_display_width: usize) -> usize {
    // No format string, just copy text
    if !format.contains(LABEL_MARKER) {
        let copy_len = min(format.len(), buffer.len() - NUL_TERMINATOR_BYTES);
        buffer[0..copy_len].copy_from_slice(format.as_bytes());
        buffer[copy_len] = 0;
        return copy_len;
    }

    // Copy the format string up to the {}
    let (first, last) = format
        .split_once(LABEL_MARKER)
        .expect("car sprite rows contain the label placeholder");
    let mut end_pos = min(first.len(), buffer.len() - NUL_TERMINATOR_BYTES);
    buffer[0..end_pos].copy_from_slice(first.as_bytes());

    // Copy the car text
    // The marker is the only part of the sprite row the label replaces, so the rest of the
    // row is what is left of the buffer for the label.
    let room = buffer.len() - (format.len() - LABEL_MARKER.len());
    let car_text = car_text(room, text_display_width, text);
    let start_pos = end_pos;
    end_pos = start_pos + car_text.len();
    buffer[start_pos..end_pos].copy_from_slice(car_text.as_bytes());

    // Add spaces for missing width if car_text is less than text_display_width
    if car_text.width() < text_display_width {
        let start_pos = end_pos;
        end_pos = start_pos + text_display_width - car_text.width();
        buffer[start_pos..end_pos].fill(b' ');
    }

    // Copy the rest of the format string
    let start_pos = end_pos;
    end_pos = start_pos + last.len();
    buffer[start_pos..end_pos].copy_from_slice(last.as_bytes());
    buffer[end_pos] = 0;
    end_pos
}

/// Truncate `text` so that it fits within both `buffer_len` (byte length) and `text_display_width` (character cells).
///
/// Graphemes are removed from the end until the text fits both constraints.
///
/// # Arguments
///
/// * `buffer_len` – Maximum byte length available in the output buffer.
/// * `text_display_width` – Maximum display width in character cells.
/// * `text` – The input text to potentially truncate.
///
/// # Returns
///
/// A substring of `text` that fits within both limits.
fn car_text(buffer_len: usize, text_display_width: usize, text: &str) -> &str {
    let mut working_text = text;

    // We need to remove clusters until we will fit in the buffer
    if working_text.width() > text_display_width || working_text.len() > buffer_len {
        for c in text.graphemes(true).rev() {
            working_text = &working_text[0..working_text.len() - c.len()];
            if !(working_text.len() > buffer_len || working_text.width() > text_display_width) {
                break;
            }
        }
    }

    working_text
}

#[cfg(test)]
mod tests {
    use core::str;

    use super::print_car;

    #[test]
    fn preserves_embedded_nul_bytes_in_the_label() {
        let mut buffer = [0u8; 64];
        let len = print_car(&mut buffer, "| {} |", "foo\0bar", 12);
        let row = str::from_utf8(&buffer[..len]).unwrap();

        assert!(
            row.contains("foo\0bar"),
            "label lost its embedded NUL: {row:?}"
        );
        assert!(row.ends_with('|'), "suffix was truncated: {row:?}");
    }
}
