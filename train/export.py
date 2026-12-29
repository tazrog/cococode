"""export.py [NAME] [MODEL] -- puts the training into the weights and gives the result to Ollama as MODEL (cococode).
"again": the weights are merged already."""
import os, subprocess, sys, shutil, torch
import gguf
from peft import PeftModel
from transformers import AutoModelForCausalLM
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); BASE = ROOT + "/models/qwen1.5b"; name = sys.argv[1] if len(sys.argv) > 1 else "lora"; model = sys.argv[2] if len(sys.argv) > 2 else "cococode"
out = f"{ROOT}/build/{name}-merged"
if "again" not in sys.argv:
    PeftModel.from_pretrained(AutoModelForCausalLM.from_pretrained(BASE, dtype=torch.float32), f"{ROOT}/build/{name}").merge_and_unload().to(torch.bfloat16).save_pretrained(out)
gguf.write(out, out + "/model.gguf", BASE)
open(out + "/Modelfile", "w").write(f'''FROM {out}/model.gguf
TEMPLATE """{{{{- range $i, $m := .Messages }}}}{{{{- $last := eq (len (slice $.Messages $i)) 1 }}}}<|im_start|>{{{{ .Role }}}}
{{{{ .Content }}}}{{{{ if not (and $last (eq .Role "assistant")) }}}}<|im_end|>
{{{{ end }}}}{{{{- if and $last (ne .Role "assistant") }}}}<|im_start|>assistant
{{{{ end }}}}{{{{- end }}}}"""
PARAMETER stop <|im_end|>
PARAMETER stop <|im_start|>
''')
oll = shutil.which("ollama") or os.path.expanduser("~/.local/ollama/bin/ollama")
subprocess.run([oll, "create", model, "-f", out + "/Modelfile"], check=True)
