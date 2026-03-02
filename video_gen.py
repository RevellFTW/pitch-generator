"""
Pitch Generator
=========================
Parses a script .txt file, extracts all "Narrator:" blocks,
uses Azure OpenAI TTS, and combines them into a
single output/narration.mp3.

Usage:
    python video_gen.py script.txt
"""

import os
import re
import sys
from pathlib import Path

from dotenv import load_dotenv
from openai import AzureOpenAI
from pydub import AudioSegment

# ── Credentials ────────────────────────────────────────────────────────────────
load_dotenv()

TTS_KEY        = os.getenv("AZURE_TTS_KEY") or os.getenv("AZURE_OPENAI_KEY")
TTS_ENDPOINT   = os.getenv("AZURE_TTS_ENDPOINT") or os.getenv("AZURE_OPENAI_ENDPOINT")
TTS_API_VER    = os.getenv("AZURE_TTS_API_VERSION", "2025-03-01-preview")
TTS_DEPLOYMENT = os.getenv("AZURE_TTS_DEPLOYMENT", "tts")

for var, val in [("TTS key", TTS_KEY), ("TTS endpoint", TTS_ENDPOINT)]:
    if not val:
        sys.exit(f"ERROR: {var} not found – set AZURE_TTS_KEY / AZURE_TTS_ENDPOINT in .env")

client = AzureOpenAI(
    api_key=TTS_KEY,
    azure_endpoint=TTS_ENDPOINT,
    api_version=TTS_API_VER,
)

OUTPUT_DIR = Path("output")
OUTPUT_DIR.mkdir(exist_ok=True)

# Silence (ms) inserted between narrator sections
PAUSE_MS = 800


def parse_narrator_blocks(script_text: str) -> list[tuple[str, str]]:
    """
    Returns a list of (section_title, narrator_text) pairs,
    one per "Narrator:" block found in the script.
    """
    # Split into sections on "Time: ..." headings
    sections = re.split(r"(?=^Time:\s)", script_text, flags=re.MULTILINE)
    results: list[tuple[str, str]] = []

    for section in sections:
        section = section.strip()
        if not section:
            continue

        # Extract section title from the first line
        first_line = section.splitlines()[0]
        title_match = re.search(r"\|\s*(.+)", first_line)
        title = title_match.group(1).strip() if title_match else first_line.strip()

        # Extract all text after "Narrator:" (may span multiple lines, stops at blank line)
        narrator_match = re.search(
            r"(?i)^Narrator:\s*(.+?)(?=\n\s*\n|\Z)",
            section,
            flags=re.DOTALL | re.MULTILINE,
        )
        if not narrator_match:
            print(f"  ⚠  No Narrator block in section: {title!r} – skipping")
            continue

        # Collapse internal newlines / extra whitespace to a single space
        narration = re.sub(r"\s+", " ", narrator_match.group(1)).strip()
        results.append((title, narration))

    return results


def synthesise(text: str, idx: int) -> Path:
    """Call Azure TTS and write MP3 to output/section_NN.mp3."""
    out = OUTPUT_DIR / f"section_{idx:02d}.mp3"
    print(f"  🔊  Synthesising section {idx + 1} …")
    response = client.audio.speech.create(
        model=TTS_DEPLOYMENT,
        voice="nova",   # alloy | echo | fable | nova | onyx | shimmer
        input=text,
        speed=1.05,
    )
    response.stream_to_file(str(out))
    return out


def concatenate(audio_paths: list[Path], pause_ms: int) -> Path:
    """Join MP3 clips with silence between them, save as output/narration.mp3."""
    print("🎛  Concatenating sections …")
    silence = AudioSegment.silent(duration=pause_ms)
    combined = AudioSegment.empty()
    for i, p in enumerate(audio_paths):
        seg = AudioSegment.from_mp3(str(p))
        if i > 0:
            combined += silence
        combined += seg
    out = OUTPUT_DIR / "narration.mp3"
    combined.export(str(out), format="mp3", bitrate="192k")
    return out


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit("Usage: python video_gen.py <script.txt>")

    script_path = Path(sys.argv[1])
    if not script_path.exists():
        sys.exit(f"ERROR: file not found: {script_path}")

    script_text = script_path.read_text(encoding="utf-8")
    blocks = parse_narrator_blocks(script_text)

    if not blocks:
        sys.exit("ERROR: no Narrator blocks found in the script.")

    print(f"📄  Found {len(blocks)} narrator section(s) in {script_path.name}\n")

    audio_paths: list[Path] = []
    for i, (title, text) in enumerate(blocks):
        print(f"  Section {i + 1}: {title}")
        print(f"           {text[:80]}{'…' if len(text) > 80 else ''}")
        audio_paths.append(synthesise(text, i))
        print()

    final = concatenate(audio_paths, PAUSE_MS)
    total_ms = sum(len(AudioSegment.from_mp3(str(p))) for p in audio_paths)
    total_ms += PAUSE_MS * (len(audio_paths) - 1)
    total_s = total_ms / 1000
    print(f"\n✅  Done!  {final}  (~{total_s:.0f}s / {total_s / 60:.1f} min)")


if __name__ == "__main__":
    main()
