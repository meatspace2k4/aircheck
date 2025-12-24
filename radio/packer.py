import os
import re
import csv
import platform
import datetime

# Config
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SOUND_DIR = os.path.join(ROOT_DIR, "radio", "Sound", "Resource", "Stream")
CSV_DIR = os.path.join(ROOT_DIR, "radio", "data")
BIN_FILE = "assets_blob.bin"
ASM_FILE = "assets.S"
HDR_FILE = "assets.h"

# Constants
YEAR_MIN = 2000
YEAR_MAX = 2060

# Regular Asset Patterns
PATTERNS = {
    "songs": re.compile(r"BGM_Audio_\d+_[A-Za-z0-9_]+_Cheap\.bwav"),
    "intros": re.compile(r"Radio_MC_KK_\d+\.bwav"),
    "outros": re.compile(r"Radio_MC_KK_Emotiocon_\d+\.bwav"),
    "jingles": re.compile(r"BGM_Radio_Jingle_[A-Za-z0-9_]+\.bwav"),
    "commercials": re.compile(r"Radio_CM_[A-Za-z0-9]+_\d+\.bwav")
}

# Aliases
ALIASES = {
    "Christmas": "XmasEve",
    "CountDown": "Countdown"
}

# Event ID Mapping (Canonical) - STRICTLY RADIO EVENTS ONLY
EVENT_IDS = {
    "none": 0,
    "totakekelive": 1,
    "carnival": 2,
    "countdown": 3,
    "easter": 4,
    "fireworks": 5,
    "halloween": 6,
    "harvestfestival": 7,
    "internationalmuseum": 8,
    "junebride": 9,
    "xmaseve": 10,
    "fishingconvention": 11,
    "insectconvention": 12,
    "genericevent": 255
}

def clean_token(raw):
    out = ""
    for c in raw:
        if c.isalnum():
            out += c
    return out

def get_event_id(label):
    norm = clean_token(label).lower()
    if not norm or norm == "eventnone": return 0
    if norm in EVENT_IDS: return EVENT_IDS[norm]
    
    # Specific Aliases found in data
    if norm == "toyday": return EVENT_IDS["xmaseve"]
    if norm == "christmas": return EVENT_IDS["xmaseve"]
    if norm == "bunnyday": return EVENT_IDS["easter"]
    if norm == "turkeyday": return EVENT_IDS["harvestfestival"]
    if norm == "harvest": return EVENT_IDS["harvestfestival"]
    
    return 0 

def nth_weekday_of_month(year, month, wday, n):
    target_py = (wday + 6) % 7 if wday != 0 else 6
    
    count = 0
    for d in range(1, 32):
        try:
            dt = datetime.date(year, month, d)
        except ValueError:
            break
        if dt.weekday() == target_py:
            count += 1
            if count == n:
                return dt
    return None

def parse_calendar():
    events = set() # (date_int, event_id) - Use set to deduplicate
    path = os.path.join(CSV_DIR, "CalendarEventParam.csv")
    if not os.path.exists(path): return []
    
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        lines = f.readlines()
        
    # Find header
    col_map = {}
    start_row = 0
    for i, line in enumerate(lines):
        if "LabelShort" in line:
            parts = line.strip().split(',')
            for ci, c in enumerate(parts):
                col_map[c.split(' ')[0].lower()] = ci
            start_row = i + 1
            break
            
    for i in range(start_row, len(lines)):
        parts = lines[i].strip().split(',')
        if len(parts) < len(col_map): continue
        
        # Check if this is a radio-relevant event
        label = parts[col_map["labelshort"]]
        eid = get_event_id(label)
        
        # Only include if it maps to a known non-generic ID (and not None)
        if eid == 0 or eid == 255: continue 
        
        # Fixed Date
        for y in range(YEAR_MIN, YEAR_MAX + 1):
            y_key = f"month{y}"
            if y_key in col_map:
                m_idx = col_map[y_key]
                d_idx = col_map.get(f"day{y}", -1)
                if d_idx >= 0:
                    try:
                        m = int(parts[m_idx])
                        d = int(parts[d_idx])
                        if m > 0 and d > 0:
                            events.add((y*10000 + m*100 + d, eid))
                            continue 
                    except: pass
            
            # Hemisphere (Use North for now as default)
            # Try "monthnorth"
            m = int(parts[col_map.get("monthnorth", -1)]) if "monthnorth" in col_map else 0
            d = int(parts[col_map.get("daynorth", -1)]) if "daynorth" in col_map else 0
            if m > 0 and d > 0:
                events.add((y*10000 + m*100 + d, eid))
                continue
                
            # Nth Weekday
            m = int(parts[col_map.get("monthnorth", -1)]) if "monthnorth" in col_map else 0
            nth = int(parts[col_map.get("weeknorth", -1)]) if "weeknorth" in col_map else 0
            wday = int(parts[col_map.get("wdaynorth", -1)]) if "wdaynorth" in col_map else 0
            if m > 0 and nth > 0:
                dt = nth_weekday_of_month(y, m, wday, nth)
                if dt:
                    events.add((dt.year*10000 + dt.month*100 + dt.day, eid))

    unique_events = sorted(list(events), key=lambda x: x[0])
    return unique_events

# Load Song Titles
song_titles = {}
s_csv = os.path.join(CSV_DIR, "Songs.csv")
if os.path.exists(s_csv):
    with open(s_csv, "r", encoding="utf-8", errors="ignore") as f:
        reader = csv.reader(f)
        next(reader, None) # Skip header
        for row in reader:
            if len(row) >= 2:
                # Filename key in CSV: BGM_Audio_001_Sanbika
                # Our filename: BGM_Audio_001_Sanbika_Cheap.bwav
                base_name = row[0].strip()
                title = row[1].strip()
                song_titles[base_name] = title

print("Packing Assets...")
current_offset = 0
bin_indices = {k: [] for k in PATTERNS} 
bin_arrays = {k: [] for k in PATTERNS} 
skipped_zero = []  # list of (filename, reason)

# Pack Audio
if os.path.exists(SOUND_DIR):
    with open(BIN_FILE, "wb") as blob:
        for f in sorted(os.listdir(SOUND_DIR)):
            path = os.path.join(SOUND_DIR, f)
            for key, pat in PATTERNS.items():
                if pat.match(f):
                    with open(path, "rb") as audio:
                        data = audio.read()
                        
                        # Strip CRC32 (last 4 bytes) and replace with zeros
                        if len(data) > 4:
                            data = data[:-4] + b'\x00\x00\x00\x00'
                            
                        size = len(data)
                        # Some Stream exports contain placeholder 0-byte files; do not include them.
                        # Keeping them would produce AssetMeta entries with size=0 and runtime "failed to load".
                        if size == 0:
                            skipped_zero.append((f, "0-byte file"))
                            break
                        # Basic BWAV sanity: header is at least 96 bytes in this project.
                        if size < 96:
                            skipped_zero.append((f, f"too small ({size} bytes)"))
                            break
                        blob.write(data)
                        
                        # Try to extract ID from filename
                        file_id = 0
                        m = re.search(r"Audio_(\d+)_", f)
                        if m: file_id = int(m.group(1))
                        else:
                            m = re.search(r"KK_(\d+)", f)
                            if m: file_id = int(m.group(1))
                            else:
                                m = re.search(r"CM_[A-Za-z]+_(\d+)", f) # Fallback for CM? 
                                # CM filename format is diverse (Normal_01, Easter_00)
                                # We mostly care about Songs for TempoMap
                                pass

                        idx = len(bin_arrays[key])
                        
                        # Title lookup
                        display_title_val = "nullptr"
                        if key == "songs":
                            # BGM_Audio_001_Sanbika_Cheap.bwav -> BGM_Audio_001_Sanbika
                            base = f.replace("_Cheap.bwav", "")
                            if base in song_titles:
                                # Escape quotes in title just in case
                                t_str = song_titles[base].replace('"', '\\"')
                                display_title_val = f'"{t_str}"'
                        
                        bin_arrays[key].append(f"{{ {current_offset}, {size}, 0.0f, {file_id}, \"{f}\", {display_title_val} }}")
                        bin_indices[key].append((f, idx))
                        
                        for find_str, replace_str in ALIASES.items():
                            if find_str in f:
                                alias_name = f.replace(find_str, replace_str)
                                idx_alias = len(bin_arrays[key])
                                bin_arrays[key].append(f"{{ {current_offset}, {size}, 0.0f, {file_id}, \"{alias_name}\", {display_title_val} }}")
                                bin_indices[key].append((alias_name, idx_alias))
                        
                        current_offset += size
                    break

if skipped_zero:
    print("WARNING: Skipped invalid audio files (not packed):")
    for name, reason in skipped_zero:
        print(f"  - {name}: {reason}")

# Generate Rules
jingle_rules = []
commercial_rules = []
jingle_map = [-1] * 1024
commercial_map = [-1] * 1024

def find_index(key, target_name):
    for name, idx in bin_indices[key]:
        if name == target_name:
            return idx
    return -1

# Jingles
j_csv = os.path.join(CSV_DIR, "RadioJingle.csv")
if os.path.exists(j_csv):
    with open(j_csv, "r", encoding="utf-8", errors="ignore") as f:
        lines = f.readlines()
        col_map = {}
        start = 0
        for i, line in enumerate(lines):
            if "MusicNo" in line:
                parts = line.strip().split(',')
                for ci, c in enumerate(parts):
                    col_map[c.split(' ')[0].lower()] = ci
                start = i + 1
                break
        for i in range(start, len(lines)):
            parts = lines[i].strip().split(',')
            if len(parts) < 2: continue
            try:
                m_no = int(parts[col_map.get("musicno", 3)])
                label = parts[col_map.get("eventlabelshort", 6)]
                rate = float(parts[col_map.get("selectrate", 4)])
                bd = int(parts[col_map.get("beforedays", 5)])
                
                fname = ""
                if 301 <= m_no <= 306: fname = f"BGM_Radio_Jingle_Normal_{m_no-300:02d}.bwav"
                elif 307 <= m_no <= 312: fname = f"BGM_Radio_Jingle_Normal_Morning_{m_no-306:02d}.bwav"
                elif 313 <= m_no <= 318: fname = f"BGM_Radio_Jingle_Normal_Night_{m_no-312:02d}.bwav"
                else:
                    tok = clean_token(label)
                    if tok == "HarvestFestival": tok = "Harvest"
                    if tok: fname = f"BGM_Radio_Jingle_{tok}_00.bwav"

                if fname:
                    idx = find_index("jingles", fname)
                    if idx >= 0: jingle_map[m_no] = idx

                eid = get_event_id(label)
                jingle_rules.append(f"{{ {m_no}, {int(rate)}, {bd}, EventId::{next(k for k,v in EVENT_IDS.items() if v == eid).title()} }}")
            except: pass

# Commercials
c_csv = os.path.join(CSV_DIR, "RadioCM.csv")
if os.path.exists(c_csv):
    with open(c_csv, "r", encoding="utf-8", errors="ignore") as f:
        lines = f.readlines()
        col_map = {}
        start = 0
        for i, line in enumerate(lines):
            if "MusicNo" in line:
                parts = line.strip().split(',')
                for ci, c in enumerate(parts):
                    col_map[c.split(' ')[0].lower()] = ci
                start = i + 1
                break
        for i in range(start, len(lines)):
            parts = lines[i].strip().split(',')
            if len(parts) < 2: continue
            try:
                m_no = int(parts[col_map.get("musicno", 2)])
                label = parts[col_map.get("eventlabelshort", 5)]
                rate = float(parts[col_map.get("selectrate", 3)])
                bd = int(parts[col_map.get("beforedays", 4)])
                
                fname = ""
                if 201 <= m_no <= 210: fname = f"Radio_CM_Normal_{m_no-200:02d}.bwav"
                elif m_no == 219: fname = "Radio_CM_OneRoom_00.bwav"
                else:
                    tok = clean_token(label)
                    if tok == "InternationalMuseum": tok = "InternationalMuseumDay"
                    if tok == "HarvestFestival": tok = "Harvest"
                    if tok: fname = f"Radio_CM_{tok}_00.bwav"
                
                if fname:
                    idx = find_index("commercials", fname)
                    if idx >= 0: commercial_map[m_no] = idx

                eid = get_event_id(label)
                commercial_rules.append(f"{{ {m_no}, {int(rate)}, {bd}, EventId::{next(k for k,v in EVENT_IDS.items() if v == eid).title()} }}")
            except: pass

# Tempo Map
tempo_entries = [] # (music_no, unique_id, tempo_class, beat_len)
tempo_map = [-1] * 1024
t_csv = os.path.join(CSV_DIR, "SoundAudioMusic.csv")
if os.path.exists(t_csv):
    with open(t_csv, "r", encoding="utf-8", errors="ignore") as f:
        lines = f.readlines()
        # Cols: MusicNo=1, UniqueID=3, TempoClass=4
        start = 0
        for i, line in enumerate(lines):
            if "AudioMusicID" in line:
                start = i + 1
                break
        for i in range(start, len(lines)):
            parts = lines[i].strip().split(',')
            if len(parts) < 5: continue
            try:
                m_no = int(parts[1])
                uid = int(parts[3])
                t_cls = int(parts[4])
                if m_no > 0 and t_cls > 0:
                    bpm = 0.0
                    if t_cls == 40: bpm = 84.0
                    elif t_cls == 50: bpm = 102.0
                    elif t_cls == 60: bpm = 126.0
                    elif t_cls == 70: bpm = 150.0
                    elif t_cls == 80: bpm = 168.0
                    
                    if bpm > 0:
                        beat_len = 60.0 / bpm
                        idx = len(tempo_entries)
                        tempo_entries.append(f"{{ {m_no}, {uid}, {t_cls}, {beat_len:.6f}f }}")
                        if m_no < 1024: tempo_map[m_no] = idx
            except: pass

# Schedule
schedule = parse_calendar()

print(f"Generating {HDR_FILE}...")
with open(HDR_FILE, "w") as h:
    h.write("#pragma once\n#include <cstdint>\n#include <cstddef>\n\n")
    h.write("extern const uint8_t assets_blob[];\n\n")
    h.write("struct AssetMeta { uint32_t offset; uint32_t size; float bar_len; int id; const char* name; const char* title; };\n\n")
    
    # Enum
    h.write("enum class EventId : uint8_t {\n")
    sorted_ids = sorted(EVENT_IDS.items(), key=lambda x: x[1])
    for name, val in sorted_ids:
        h.write(f"    {name.title()} = {val},\n")
    h.write("};\n\n")

    # Assets
    for key, entries in bin_arrays.items():
        if not entries:
            h.write(f"const AssetMeta bin_{key}[] = {{}};\nconst size_t bin_{key}_count = 0;\n\n")
        else:
            h.write(f"const AssetMeta bin_{key}[] = {{\n    " + ",\n    ".join(entries) + f"\n}};\nconst size_t bin_{key}_count = {len(entries)};\n\n")

    # Lookup
    h.write(f"const int16_t jingle_lookup[1024] = {{ " + ", ".join(map(str, jingle_map)) + " };\n")
    h.write(f"const int16_t commercial_lookup[1024] = {{ " + ", ".join(map(str, commercial_map)) + " };\n\n")

    # Rules
    h.write("struct Rule { int music_no; int rate; int before_days; EventId event_id; };\n")
    h.write(f"const Rule bin_jingle_rules[] = {{\n    " + ",\n    ".join(jingle_rules) + f"\n}};\nconst size_t bin_jingle_rules_count = {len(jingle_rules)};\n\n")
    h.write(f"const Rule bin_commercial_rules[] = {{\n    " + ",\n    ".join(commercial_rules) + f"\n}};\nconst size_t bin_commercial_rules_count = {len(commercial_rules)};\n\n")

    # Tempo
    h.write("struct TempoEntry { int music_no; int unique_id; int tempo_class; float beat_len; };\n")
    h.write(f"const TempoEntry bin_tempo_entries[] = {{\n    " + ",\n    ".join(tempo_entries) + f"\n}};\nconst size_t bin_tempo_count = {len(tempo_entries)};\n")
    h.write(f"const int16_t tempo_lookup[1024] = {{ " + ", ".join(map(str, tempo_map)) + " };\n\n")

    # Schedule
    h.write("struct EventOccurrence { uint32_t ymd; EventId id; };\n")
    h.write("const EventOccurrence bin_schedule[] = {\n")
    for ymd, eid in schedule:
        ename = next(k for k,v in EVENT_IDS.items() if v == eid).title()
        h.write(f"    {{ {ymd}, EventId::{ename} }},\n")
    h.write(f"}};\nconst size_t bin_schedule_count = {len(schedule)};\n")

# ASM
print(f"Generating {ASM_FILE}...")
system_name = platform.system()
is_macos = (system_name == "Darwin")
asm_lines = [
    ".global _assets_blob" if is_macos else ".global assets_blob",
    ".section __TEXT,__const" if is_macos else ".section .rodata",
    ".align 4",
    "_assets_blob:" if is_macos else "assets_blob:",
    f".incbin \"{BIN_FILE}\"",
    ".align 4",
]
with open(ASM_FILE, "w") as s:
    s.write("\n".join(asm_lines) + "\n")

print("Done.")
