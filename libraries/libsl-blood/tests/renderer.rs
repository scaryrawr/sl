use std::convert::Infallible;

use libsl_blood::{
    create_c51, create_d51, create_logo, RenderError, RenderTarget, ScreenSize, TrainOptions,
};

#[derive(Default)]
struct RecordingTarget(Vec<(i32, i32, String)>);

impl RenderTarget for RecordingTarget {
    type Error = Infallible;

    fn draw_str(&mut self, y: i32, x: i32, text: &str) -> Result<(), Self::Error> {
        self.0.push((y, x, text.to_owned()));
        Ok(())
    }
}

#[test]
fn all_train_styles_draw_and_finish_offscreen() {
    for create in [create_d51::<&str, RecordingTarget>, create_c51, create_logo] {
        let mut train = create(TrainOptions::default());
        let screen = ScreenSize::new(80, 24);
        let mut target = RecordingTarget::default();
        train.render(0, &["alpha"], screen, &mut target).unwrap();
        assert!(!target.0.is_empty());
        assert!(target.0.iter().all(|(y, x, _)| *y >= 0 && *x >= 0));
        assert_eq!(
            train.render(-1000, &[], screen, &mut target),
            Err(RenderError::Offscreen)
        );
    }
}

#[test]
fn reset_replays_smoke_and_frames() {
    let mut train = create_d51::<&str, RecordingTarget>(TrainOptions::default());
    let mut target = RecordingTarget::default();
    let screen = ScreenSize::new(80, 24);
    let mut expected = Vec::new();
    for x in (0..80).rev() {
        target.0.clear();
        train.render(x, &[], screen, &mut target).unwrap();
        expected.push(target.0.clone());
    }
    train.reset();
    for (x, frame) in (0..80).rev().zip(expected) {
        target.0.clear();
        train.render(x, &[], screen, &mut target).unwrap();
        assert_eq!(target.0, frame, "frame at x={x}");
    }
}

#[test]
fn trains_have_independent_state() {
    let mut first = create_d51::<&str, RecordingTarget>(TrainOptions::default());
    let mut second = create_logo::<&str, RecordingTarget>(TrainOptions::new(true, true, true));
    let mut control = create_d51::<&str, RecordingTarget>(TrainOptions::default());
    let screen = ScreenSize::new(80, 24);
    for x in (0..80).rev() {
        let mut actual = RecordingTarget::default();
        let mut expected = RecordingTarget::default();
        first.render(x, &[], screen, &mut actual).unwrap();
        second
            .render(x, &[], screen, &mut RecordingTarget::default())
            .unwrap();
        control.render(x, &[], screen, &mut expected).unwrap();
        assert_eq!(actual.0, expected.0);
    }
}

struct FailingTarget;

impl RenderTarget for FailingTarget {
    type Error = &'static str;

    fn draw_str(&mut self, _: i32, _: i32, _: &str) -> Result<(), Self::Error> {
        Err("output closed")
    }
}

#[test]
fn target_errors_propagate() {
    let mut train = create_d51::<&str, FailingTarget>(TrainOptions::default());
    assert_eq!(
        train.render(40, &[], ScreenSize::new(80, 24), &mut FailingTarget),
        Err(RenderError::Target("output closed"))
    );
}
