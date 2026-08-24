#!/usr/bin/env python3
import re
import json
import hashlib
import os
from pathlib import Path


def compute_sha256(path_str, fallback_name):
    try:
        p = Path(path_str)
        if p.exists() and p.is_file():
            h = hashlib.sha256()
            with p.open('rb') as f:
                for chunk in iter(lambda: f.read(8192), b''):
                    h.update(chunk)
            return h.hexdigest()
    except Exception:
        pass
    # deterministic fallback
    return hashlib.sha256(fallback_name.encode()).hexdigest()


def is_sink_line(line: str) -> bool:
    return 'The sink' in line and 'was called with values from the following sources' in line


def parse_file(txt_path: Path):
    text = txt_path.read_text(errors='ignore')
    lines = text.splitlines()

    # find APK path in header
    apk_path = None
    for l in lines[:40]:
        if l.startswith('APK:'):
            apk_path = l.split('APK:', 1)[1].strip()
            break

    apk_sha = compute_sha256(apk_path, txt_path.stem)

    results = []
    n = len(lines)
    sink_indices = [idx for idx, line in enumerate(lines) if is_sink_line(line)]
    for pos, i in enumerate(sink_indices):
        line = lines[i]
        block_end = sink_indices[pos + 1] if pos + 1 < len(sink_indices) else n

        # extract sink signature (first angle-bracketed token)
        sink_m = re.search(r'(<[^>]+>)', line)
        sink_sig = sink_m.group(1) if sink_m else ''

        block_lines = lines[i + 1:block_end]

        # Gather the explicit source statements that appear before the path section.
        sources = []
        path_start = None
        for rel_idx, sline in enumerate(block_lines):
            if 'on Path:' in sline:
                path_start = rel_idx + 1
                break

            # Source statements are logged on lines like:
            # [main] INFO ... - - r5 = virtualinvoke ... <source>() in method <caller>()
            # The actual source is the first angle-bracketed signature on the line.
            if ('virtualinvoke' in sline or 'staticinvoke' in sline) and ' - ' in sline:
                m = re.search(r'(<[^>]+>)', sline)
                if m:
                    sources.append(m.group(1))

        # gather path after "on Path:" if present
        path_str = ''
        if path_start is not None:
            path_parts = []
            for sline in block_lines[path_start:]:
                l = sline.strip()
                if l == '' or is_sink_line(l):
                    break
                if l.startswith('->'):
                    p = l.lstrip('->').strip()
                    if p:
                        path_parts.append(p)
                else:
                    # also accept lines like '<package.Class: ...>' without arrow
                    if '<' in l and '>' in l:
                        path_parts.append(l)
            path_str = ' -> '.join(path_parts)

        # fallback: try to collect the small block after the sink if no path parts
        if not path_str:
            path_parts = []
            for sline in block_lines:
                l = sline.strip()
                if l == '' or is_sink_line(l):
                    break
                if l.startswith('->'):
                    path_parts.append(l.lstrip('->').strip())
            path_str = ' -> '.join(path_parts)

        if not sources:
            # No explicit source line was found; keep the result but mark the source as unknown.
            results.append({"source": "", "sink": sink_sig, "reason": path_str})
        else:
            # deduplicate sources preserving order
            seen = set()
            unique_sources = []
            for s in sources:
                if s not in seen:
                    seen.add(s)
                    unique_sources.append(s)
            for s in unique_sources:
                results.append({"source": s, "sink": sink_sig, "reason": path_str})

    # If the analyzer reported a specific number of leaks, enforce it (trim or empty accordingly)
    found_m = re.search(r'Found\s+(\d+)\s+leaks', text)
    if found_m:
        expected = int(found_m.group(1))
        # deduplicate full result tuples while preserving order
        seen_pairs = set()
        deduped = []
        for r in results:
            key = (r.get('source'), r.get('sink'), r.get('reason'))
            if key not in seen_pairs:
                seen_pairs.add(key)
                deduped.append(r)
        if expected == 0:
            results = []
        else:
            results = deduped[:expected]

    return {"apk_sha256": apk_sha, "results": results}


def main():
    repo_root = Path(__file__).resolve().parents[2]
    raw_root = repo_root / 'raw_results' / 'flowdroid'
    out_root = repo_root / 'generated' / 'merged_results' / 'flowdroid'

    if not raw_root.exists():
        print('raw_results/flowdroid not found; run from repository root')
        return

    for txt in raw_root.rglob('*.txt'):
        # expect structure raw_results/flowdroid/{category}/{testcase}/file.txt
        rel = txt.relative_to(raw_root)
        parts = rel.parts
        if len(parts) >= 2:
            category = parts[0]
            testcase = parts[1]
        else:
            category = 'unknown'
            testcase = txt.stem

        out_dir = out_root / category / testcase
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / f'{testcase}.json'

        parsed = parse_file(txt)
        out_file.write_text(json.dumps(parsed, indent=2))
        print(f'Wrote {out_file}')


if __name__ == '__main__':
    main()
