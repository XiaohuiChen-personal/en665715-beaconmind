"""Tests of the car part's input path (beaconmind.demo.car_part): the recorder's frame index, the join of the
backend's detections to its frames, and the phone-clip alignment through ffmpeg (skipped without an ffmpeg).

AI-assisted: Claude Opus 5.5 via Claude Code, 2026-11-24: wrote these tests; 2026-11-29: the side-by-side layout
tests.
"""
import json

import pytest

pytest.importorskip("PIL")

from beaconmind.demo import car_part as CP  # noqa: E402
from beaconmind.demo import ffmpeg as F  # noqa: E402
from beaconmind.demo import timeline as TL  # noqa: E402


def _index(folder, rows):
    folder.mkdir(parents=True)
    (folder / "index.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))


def test_camera_index_prefers_the_backend_frames_and_skips_errors(tmp_path):
    _index(tmp_path / "frames", [{"n": 1, "file": "000001_2000000000.jpg", "t_resp_ns": 2_000_000_000}])
    assert [round(t, 3) for t, _ in CP.camera_index(str(tmp_path))] == [2.0]
    _index(tmp_path / "frames_backend", [
        {"n": 2, "file": "000002_3500000000.jpg", "t_resp_ns": 3_500_000_000},
        {"n": 1, "file": "000001_3000000000.jpg", "t_resp_ns": 3_000_000_000},
        {"n": 3, "error": "CameraError: timeout", "t_resp_ns": 4_000_000_000}])
    idx = CP.camera_index(str(tmp_path))
    assert [t for t, _ in idx] == [3.0, 3.5]
    assert idx[0][1].endswith("frames_backend/000001_3000000000.jpg")


def test_frame_detections_join_the_fused_detection_to_every_frame_it_used():
    backend = [{"type": "step", "step": 4,
                "sense": {"detections": [{"det": 0, "id": 12, "range_m": 1.85, "bearing_deg": 5.0}]},
                "frames": [{"file": "a.jpg"}, {"file": "b.jpg"}],
                "detections_internal": [{"det": 0, "id": 12, "base_xyz_m": [1.84, 0.16, 0.23]}]},
               {"type": "halt", "step": 5}]
    out = CP.frame_detections(backend)
    assert set(out) == {"a.jpg", "b.jpg"}
    step, dets = out["b.jpg"]
    assert step == 4 and dets[0]["range_m"] == 1.85 and dets[0]["base_xyz_m"] == [1.84, 0.16, 0.23]


def test_stripe_values_wrap_and_encode_centiseconds():
    assert CP.stripe_value(1000.25, 1000) == 25
    assert CP.stripe_value(1000.0 + (1 << 24) / 100.0, 1000) == 0


@pytest.mark.skipif(F.find_ffmpeg() is None, reason="no ffmpeg on this machine")
def test_phone_frames_show_the_instants_the_timeline_asks_for(tmp_path):
    exe = F.find_ffmpeg()
    base, epoch0 = 5000.0, 5003.0                       # the clip's frame k shows epoch 5003 + k / 30
    clip = CP.make_standin_phone(exe, str(tmp_path / "clip.mp4"), epoch0, 6.0, base, fps=30, size=(640, 360))
    car = CP.CarPart.__new__(CP.CarPart)               # only what phone_frames needs
    car.sync, car.phone, car.fps = TL.clock_sync([(1.0, epoch0 + 1.0)]), clip, 25
    box = (0, (CP.PHONE[3] - int(360 * CP.PHONE[2] / 640)) // 2, CP.PHONE[2], int(90 * CP.PHONE[2] / 640))
    for piece in (TL.Piece(5004.0, 5005.0, 1.0, "move"), TL.Piece(5004.0, 5008.0, 8.0, "think")):
        n = TL.n_frames(piece, 25)
        want = [w for _i, w, _j in TL.frame_times([piece], 25)]
        got = [CP.read_stripe(img, box, 0.85) / 100.0 + base for img in car.phone_frames(exe, piece, n)]
        assert len(got) == n
        # within half a frame of the 30 fps clip, plus the H.264 and resize margin of one frame
        assert max(abs(g - w) for g, w in zip(got, want)) <= 1.0 / 30 + 1e-6


# ---------------------------------------------------------------- the side-by-side layout (2026-11-29)
# AI-assisted: Claude Opus 5.5 via Claude Code, 2026-11-29: added these tests.

def test_the_layout_puts_phone_and_camera_side_by_side_at_about_the_same_size():
    boxes = {"header": CP.HEADER, "phone": CP.PHONE, "camera": CP.CAM, "caption": CP.CAPTION, "room": CP.TOPV,
             "step": CP.PANEL, "provenance": CP.PROV}
    for name, (x, y, w, h) in boxes.items():
        assert x >= 0 and y >= 0 and x + w <= 1920 and y + h <= 1080, name
    names = list(boxes)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            ax, ay, aw, ah = boxes[a]
            bx, by, bw, bh = boxes[b]
            assert ax + aw <= bx or bx + bw <= ax or ay + ah <= by or by + bh <= ay, (a, b)
    area = lambda box: box[2] * box[3]  # noqa: E731
    assert 0.8 < area(CP.CAM) / area(CP.PHONE) < 1.25                    # about the size of the phone video
    assert CP.PHONE[2] * 16 == CP.PHONE[3] * 9 and CP.CAM[2] * 3 == CP.CAM[3] * 4   # portrait clip, 4:3 camera
    assert CP.PHONE[1] == CP.CAM[1] and CP.PHONE[0] + CP.PHONE[2] == CP.CAM[0]       # side by side


def test_detector_frames_are_only_the_frames_a_sensing_used(tmp_path):
    folder = tmp_path / "frames_backend"
    folder.mkdir()
    for name in ("a.jpg", "b.jpg", "c.jpg"):
        (folder / name).write_bytes(b"x")
    backend = [{"type": "step", "step": 0, "frames": [{"file": "b.jpg", "t_resp_ns": 2_000_000_000},
                                                      {"file": "a.jpg", "t_resp_ns": 1_000_000_000}]},
               {"type": "halt", "step": 1, "frames": [{"file": "c.jpg", "t_resp_ns": 3_000_000_000}]}]
    got = CP.detector_frames(backend, str(tmp_path))
    assert [(t, p.split("/")[-1], k, j, n) for t, p, k, j, n in got] == [(1.0, "a.jpg", 0, 1, 2), (2.0, "b.jpg", 0, 0, 2)]


def test_camera_view_fills_its_box_and_outlines_a_detection(tmp_path):
    from PIL import Image
    from beaconmind.demo import draw as D
    from beaconmind.demo import panels as P
    jpg = tmp_path / "f.jpg"
    Image.new("RGB", (1024, 768), (90, 90, 90)).save(jpg)
    img = P.camera_view((880, 660), str(jpg), [{"id": 12, "range_m": 1.8, "bearing_deg": 0.0}], None,
                        label="car camera", sub="step 3 look")
    assert img.size == (880, 660)
    colours = set(img.getdata())
    assert D.SEEN_FILL in colours                            # the detection's line and label
    assert img.getpixel((200, 600)) == (90, 90, 90) == img.getpixel((870, 330))   # no letterbox bars
    empty = P.camera_view((880, 660), None)
    assert empty.size == (880, 660)


def test_decode_command_crops_and_never_decodes_sound():
    dec = F.decode_cmd("ffmpeg", "clip.mp4", 10.0, 2.0, 1.0, 25, (540, 960), 50, crop=(0.1, 0.0, 0.9, 1.0))
    vf = dec[dec.index("-vf") + 1]
    assert "crop=iw*0.8:ih*1.0:iw*0.1:ih*0.0," in vf and vf.index("crop") < vf.index("scale")
    assert "-an" in dec
    assert "crop" not in F.decode_cmd("ffmpeg", "clip.mp4", 10.0, 2.0, 1.0, 25, (540, 960), 50)[8]


def test_privacy_masks_blur_only_their_box_and_never_a_used_tag(tmp_path):
    from PIL import Image, ImageDraw
    from beaconmind.demo import panels as P
    jpg = tmp_path / "f.jpg"
    img = Image.new("RGB", (1024, 768), (200, 200, 200))
    dr = ImageDraw.Draw(img)
    for x in range(0, 1024, 8):                               # fine stripes: detail a blur must remove
        dr.line([(x, 0), (x, 767)], fill=(0, 0, 0), width=3)
    img.save(jpg, quality=95)
    view = P.camera_view((1024, 768), str(jpg), masks=[(0, 0, 400, 768)])
    left = [view.getpixel((x, 300))[0] for x in range(100, 300)]
    right = [view.getpixel((x, 300))[0] for x in range(600, 800)]
    assert max(left) - min(left) < 40 < max(right) - min(right)   # stripes gone inside the box, kept outside

    class Cam:                                                 # projects every tag onto a fixed square
        fx = 500.0

    import beaconmind.demo.panels as panels
    real = panels._tag_outline
    panels._tag_outline = lambda camera, d: [(100, 100), (150, 100), (150, 150), (100, 150)]
    try:
        det = [{"id": 5, "range_m": 1.0, "base_xyz_m": [1.0, 0.0, 0.2]}]
        with pytest.raises(ValueError):
            P.camera_view((1024, 768), str(jpg), det, Cam(), masks=[(0, 0, 400, 768)])
        P.camera_view((1024, 768), str(jpg), det, Cam(), masks=[(500, 0, 900, 768)])   # away from the tag: fine
    finally:
        panels._tag_outline = real


def test_privacy_mask_entries_need_a_reason_and_a_known_frame():
    ok = [{"file": "a.jpg", "box": [0, 0, 10, 10], "reason": "privacy: person in frame"}]
    assert CP.privacy_masks(ok, ["a.jpg"]) == {"a.jpg": [[0.0, 0.0, 10.0, 10.0]]}
    for bad in ([dict(ok[0], reason="")], [dict(ok[0], file="b.jpg")], [dict(ok[0], box=[5, 0, 1, 10])]):
        with pytest.raises(ValueError):
            CP.privacy_masks(bad, ["a.jpg"])
