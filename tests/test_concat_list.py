"""The list ffmpeg joins the voiced clips from: a video whose name has an apostrophe in it
("Stop Trading VAH and VAL Like They're Fixed Levels") failed every dub at "Concatenating
audio segments", because the ' ended ffmpeg's quoted path."""
import shutil
import subprocess
import wave

import pytest

import voxa

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def _wav(path, frames):
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(8000)
        out.writeframes(b"\x00\x01" * frames)


def test_an_apostrophe_in_the_path_is_escaped_the_way_ffmpeg_reads_it(tmp_path):
    listing = tmp_path / "concat_list.txt"
    voxa.write_concat_list(listing, ["file '/jobs/They're here/put_0.wav'", "file '/a/b.wav'"])
    assert listing.read_text(encoding="utf-8").splitlines() == [
        "file '/jobs/They'\\''re here/put_0.wav'", "file '/a/b.wav'"]


@needs_ffmpeg
def test_ffmpeg_joins_clips_from_a_folder_with_an_apostrophe_and_azerbaijani_letters(tmp_path):
    work = tmp_path / "Like They're Fixed Levels — şəhər [Rjo9gSw6XvI]_work"
    work.mkdir()
    clips = [work / "put_0.wav", work / "sil_1.wav", work / "put_1.wav"]
    for clip, frames in zip(clips, (800, 400, 1200)):
        _wav(clip, frames)
    listing = work / "concat_list.txt"
    voxa.write_concat_list(listing, [f"file '{clip}'" for clip in clips])
    joined = work / "voiceover.wav"
    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(listing),
                    "-c", "copy", str(joined)], capture_output=True, check=True)
    with wave.open(str(joined)) as result:
        assert result.getnframes() == 2400
