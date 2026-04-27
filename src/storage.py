import json
import os

def load_json(file_path, default=None):
    if default is None:
        default = []
    if os.path.exists(file_path):
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                if file_path.endswith('.jsonl'):
                    return [json.loads(line) for line in f if line.strip()]
                return json.load(f)
        except (json.JSONDecodeError, IOError):
            return default
    return default

def save_json(data, file_path):
    with open(file_path, 'w', encoding='utf-8') as f:
        if file_path.endswith('.jsonl'):
            for item in data:
                f.write(json.dumps(item, ensure_ascii=False) + '\n')
        else:
            json.dump(data, f, indent=4, ensure_ascii=False)
