#!/usr/bin/env python3
"""
Estrae il primo blocco JSON valido (oggetto o array) da stdin.
Strategia:
  1. Cerca un fenced block ```json ... ```
  2. Altrimenti scansiona il testo cercando '{' o '[' e prova a chiudere
     bilanciando le parentesi (rispettando stringhe ed escape).
Stampa il JSON trovato su stdout, o esce con codice 1 se non lo trova.
"""
import sys
import json
import re

def find_fenced(text):
    m = re.search(r"```json\s*\n(.*?)\n```", text, re.DOTALL)
    if m:
        return m.group(1)
    return None

def find_balanced(text):
    n = len(text)
    i = 0
    while i < n:
        c = text[i]
        if c in '{[':
            opener = c
            closer = '}' if c == '{' else ']'
            depth = 0
            in_str = False
            esc = False
            j = i
            while j < n:
                ch = text[j]
                if in_str:
                    if esc:
                        esc = False
                    elif ch == '\\':
                        esc = True
                    elif ch == '"':
                        in_str = False
                else:
                    if ch == '"':
                        in_str = True
                    elif ch == opener:
                        depth += 1
                    elif ch == closer:
                        depth -= 1
                        if depth == 0:
                            candidate = text[i:j+1]
                            try:
                                json.loads(candidate)
                                return candidate
                            except json.JSONDecodeError:
                                break
                j += 1
        i += 1
    return None

def main():
    text = sys.stdin.read()
    candidate = find_fenced(text)
    if candidate:
        try:
            json.loads(candidate)
            sys.stdout.write(candidate)
            return 0
        except json.JSONDecodeError:
            pass
    candidate = find_balanced(text)
    if candidate:
        sys.stdout.write(candidate)
        return 0
    return 1

if __name__ == "__main__":
    sys.exit(main())