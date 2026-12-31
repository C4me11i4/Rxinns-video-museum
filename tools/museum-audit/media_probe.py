#!/usr/bin/env python3
"""Local media header inspection only. This never downloads, decodes audio, edits, or publishes media."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

# Restrict to common video containers; no remote URLs, playlists or manifests.
EXTENSIONS = {".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v", ".flv", ".wmv"}

def local_path(value):
    raw = str(value)
    if "://" in raw or raw.startswith(("\\\\", "//")):
        raise ValueError("Only authorized local video files are accepted.")
    p = Path(raw).resolve(strict=True)
    if str(p).startswith(("\\\\", "//")) or not p.is_file() or p.suffix.lower() not in EXTENSIONS:
        raise ValueError("Only a trusted local video container is accepted.")
    return p

def inspect_header(path, ffprobe="ffprobe", timeout=15):
    """Track presence is not proof of actual audibility or source/music rights."""
    p = local_path(path)
    if not 1 <= timeout <= 60:
        raise ValueError("Timeout must be 1..60 seconds.")
    cmd = [ffprobe, "-v", "error", "-protocol_whitelist", "file", "-show_entries",
           "stream=index,codec_type,codec_name:format=format_name", "-of", "json", "-i", str(p)]
    try:
        run = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=timeout, check=False)
        if run.returncode != 0:
            raise ValueError("nonzero probe exit")
        data = json.loads(run.stdout)
        if not isinstance(data.get("streams"), list):
            raise ValueError("missing streams")
        types = [s.get("codec_type") for s in data["streams"]]
        v, a = types.count("video"), types.count("audio")
        result = "no_video_stream" if not v else (
            "audio_stream_present" if a else "no_audio_stream_detected")
        return {"status":result,"video_streams":v,"audio_streams":a,
                "container":data.get("format",{}).get("format_name"),
                "audio_rights_status":"unknown","public_submit_authorized":False,
                "network_media_fetched":False}
    except (OSError, ValueError, TypeError, AttributeError, subprocess.TimeoutExpired) as e:
        return {"status":"probe_failed","error_class":type(e).__name__,
                "video_streams":None,"audio_streams":None,
                "audio_rights_status":"unknown","public_submit_authorized":False,
                "network_media_fetched":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("media",help="A trusted local video container you may inspect")
    p.add_argument("--ffprobe",default="ffprobe",help="Previously installed trusted ffprobe executable")
    p.add_argument("--timeout",type=int,default=15)
    args=p.parse_args()
    try:
        result=inspect_header(args.media,args.ffprobe,args.timeout)
    except (ValueError,OSError) as e:
        p.error(str(e))
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 1 if result["status"]=="probe_failed" else 0
if __name__=="__main__":
    sys.exit(main())
