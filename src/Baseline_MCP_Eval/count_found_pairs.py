import os
import json

def load_pairs(json_path):
    with open(json_path, 'r') as f:
        return json.load(f)

def find_pairs_in_results(apk_hash, pairs, results_dir):
    found = {}
    apk_results_dir = os.path.join(results_dir, apk_hash)
    if not os.path.isdir(apk_results_dir):
        return found
    for fname in os.listdir(apk_results_dir):
        fpath = os.path.join(apk_results_dir, fname)
        if fname.endswith('.txt'):
            try:
                with open(fpath, 'r') as f:
                    lines = [line.strip() for line in f.readlines()]
            except Exception:
                continue
            for pair in pairs:
                src = pair['source']
                sink = pair['sink']
                if (src, sink) in found:
                    continue
                src_line = f"{src} -> _SOURCE_"
                sink_line = f"{sink} -> _SINK_"
                if src_line in lines and sink_line in lines:
                    found[(src, sink)] = fname
    return found

def main():
    prompt_json = 'prompt/source_sink_pairs.json'
    results_dir = 'results'
    pairs_data = load_pairs(prompt_json)
    total_found = set()
    found_by_app = {}
    for apk, pairs in pairs_data.items():
        apk_hash = apk.replace('.apk', '')
        found = find_pairs_in_results(apk_hash, pairs, results_dir)
        found_by_app[apk] = found
        total_found.update(found.keys())

    print("="*40)
    print(f"Totale coppie trovate almeno una volta: {len(total_found)}")
    print("="*40)
    print("\nDettaglio per app:")

    analysis_path = 'analysis/autoflowdroid_results.txt'
    analysis_lines = []
    try:
        with open(analysis_path, 'r', encoding='utf-8-sig') as f:
            analysis_lines = [line.strip() for line in f.readlines()]
    except Exception:
        analysis_lines = []

    def get_analysis_block(apk_hash):
        block = []
        found_header = False
        skip_next_separator = False
        for line in analysis_lines:
            if line.strip() == apk_hash.strip():
                found_header = True
                skip_next_separator = True
                continue
            if found_header:
                if line.startswith('=') and len(line) > 10:
                    if skip_next_separator:
                        skip_next_separator = False
                        continue  # salta il === subito dopo l'hash
                    else:
                        break  # === del blocco successivo, fine blocco
                if line:
                    block.append(line)
        return block

    for apk, found in found_by_app.items():
        if found:
            print("-"*40)
            print(f"APK: {apk}")
            print("-"*40)
            apk_hash = apk.replace('.apk', '')
            analysis_block = get_analysis_block(apk_hash)
            for (src, sink), fname in found.items():
                ext = os.path.splitext(fname)[1]
                file_type = "TXT" if ext == ".txt" else ("JSON" if ext == ".json" else "ALTRO")
                analysis_line = None
                for line in analysis_block:
                    if line.startswith(f"{fname}:"):
                        analysis_line = line
                        break
                print("    ----")
                print(f"    source: {src}")
                print(f"    sink:   {sink}")
                print(f"    file:   {fname} [{file_type}]")
                if analysis_line:
                    print(f"    analysis: {analysis_line}")
                else:
                    print(f"    analysis: Nessuna riga di analysis trovata")
                print("    ----")
            print("\n")

if __name__ == '__main__':
    main()