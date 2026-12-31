from pathlib import Path
import json
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import media_probe as m

class MediaProbe(unittest.TestCase):
    def make_local(self,td,name="synthetic.mp4"):
        p=Path(td)/name
        p.write_bytes(b"synthetic header test; mocked probe")
        return p
    def run_fake(self,types):
        return subprocess.CompletedProcess([],0,json.dumps({"streams":[{"codec_type":i} for i in types],"format":{"format_name":"mock"}}),"")
    def test_video_without_audio(self):
        with tempfile.TemporaryDirectory() as td:
            p=self.make_local(td)
            with patch("media_probe.subprocess.run",return_value=self.run_fake(["video"])) as call:
                r=m.inspect_header(p)
                args=call.call_args.args[0]
                self.assertEqual(args[args.index("-protocol_whitelist")+1],"file")
                self.assertEqual(r["status"],"no_audio_stream_detected")
                self.assertFalse(r["public_submit_authorized"])
    def test_audio_stream_presence_not_rights(self):
        with tempfile.TemporaryDirectory() as td:
            p=self.make_local(td)
            with patch("media_probe.subprocess.run",return_value=self.run_fake(["video","audio","audio"])):
                r=m.inspect_header(p)
                self.assertEqual(r["audio_streams"],2)
                self.assertEqual(r["status"],"audio_stream_present")
                self.assertEqual(r["audio_rights_status"],"unknown")
    def test_nonzero_and_timeout_not_silent(self):
        with tempfile.TemporaryDirectory() as td:
            p=self.make_local(td)
            with patch("media_probe.subprocess.run",return_value=subprocess.CompletedProcess([],1,"","bad file")):
                self.assertEqual(m.inspect_header(p)["status"],"probe_failed")
            with patch("media_probe.subprocess.run",side_effect=subprocess.TimeoutExpired(["ffprobe"],1)):
                r=m.inspect_header(p)
                self.assertEqual(r["status"],"probe_failed")
                self.assertIsNone(r["audio_streams"])
    def test_audio_only_not_video(self):
        with tempfile.TemporaryDirectory() as td:
            p=self.make_local(td)
            with patch("media_probe.subprocess.run",return_value=self.run_fake(["audio"])):
                self.assertEqual(m.inspect_header(p)["status"],"no_video_stream")
    def test_reject_remote_or_playlist(self):
        with patch("media_probe.subprocess.run") as call:
            with self.assertRaises(ValueError): m.inspect_header("https://example.invalid/video.mp4")
            with tempfile.TemporaryDirectory() as td:
                p=self.make_local(td,"synthetic.m3u8")
                with self.assertRaises(ValueError): m.inspect_header(p)
            call.assert_not_called()
if __name__=="__main__": unittest.main()
