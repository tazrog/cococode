"""train.py MINUTES [NAME] [again] -- trains Qwen2.5-Coder-1.5B on build/lessons.jsonl with LoRA, on the CPU.
Saves build/NAME every 10 minutes; "again" goes on from there.  Every 20th lesson is held out to see how it does."""
import json, math, os, random, sys, time
import torch
from peft import LoraConfig, PeftModel, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); BASE = ROOT + "/models/qwen1.5b"
mins = float(sys.argv[1]); name = sys.argv[2] if len(sys.argv) > 2 else "lora"; again = "again" in sys.argv; OUT = f"{ROOT}/build/{name}"
torch.set_num_threads(int(os.environ.get("THREADS", 6))); random.seed(1 + again); torch.manual_seed(1)
tk = AutoTokenizer.from_pretrained(BASE)
def encode(x):
    ms = x["messages"]; pre = ms[-1]["content"] if ms[-1]["role"] == "assistant" else ""; ms = ms[:-1] if pre else ms
    a = tk.apply_chat_template(ms, tokenize=False, add_generation_prompt=True) + pre
    i = tk(a, add_special_tokens=False)["input_ids"]; o = tk(x["answer"] + "<|im_end|>", add_special_tokens=False)["input_ids"]; return i, o
data = [encode(json.loads(l)) for l in open(ROOT + "/build/lessons.jsonl")]
held = data[::20]; data = [d for i, d in enumerate(data) if i % 20 and len(d[0]) + len(d[1]) < 900]
held = [d for d in held if len(d[0]) + len(d[1]) < 500][:16]
m = AutoModelForCausalLM.from_pretrained(BASE, dtype=torch.float32, attn_implementation="sdpa"); m.config.use_cache = False
if again: m = PeftModel.from_pretrained(m, OUT, is_trainable=True)
else: m = get_peft_model(m, LoraConfig(r=16, lora_alpha=32, target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "up_proj", "down_proj", "gate_proj"], layers_to_transform=list(range(8, 28)), task_type="CAUSAL_LM"))
core = m.base_model.model; ps = [p for p in m.parameters() if p.requires_grad]; opt = torch.optim.AdamW(ps, lr=2e-4, weight_decay=.01)
def loss_of(d):
    i, o = d; h = core.model(input_ids=torch.tensor([i + o])).last_hidden_state[0, len(i) - 1:-1]          # only the answer is marked
    return torch.nn.functional.cross_entropy(core.lm_head(h), torch.tensor(o))
def test():
    m.eval()
    with torch.no_grad(): v = sum(loss_of(d).item() for d in held) / len(held)
    m.train(); return v
t0 = time.time(); print(f"{len(data)} lessons, {sum(len(a) + len(b) for a, b in data) / len(data):.0f} tokens each, {sum(p.numel() for p in ps) / 1e6:.1f}M weights to train; held out {test():.3f}", flush=True)
ACC = 4; k = s = 0; run = []; saved = time.time(); order = []; t1 = time.time(); peak = 2e-4 if not again else 1e-4
while time.time() - t1 < mins * 60:
    if not order: order = random.sample(range(len(data)), len(data))
    f = (time.time() - t1) / (mins * 60)
    for g in opt.param_groups: g["lr"] = peak * min(1, (s + 1) / 20) * (.05 + .95 * .5 * (1 + math.cos(math.pi * f)))
    l = loss_of(data[order.pop()]); (l / ACC).backward(); run.append(l.item()); k += 1
    if k % ACC == 0: torch.nn.utils.clip_grad_norm_(ps, 1.0); opt.step(); opt.zero_grad(set_to_none=True); s += 1
    if k in (4, 20) or k % 200 == 0: print(f"{(time.time() - t1) / 60:.1f} min, {k} lessons, loss {sum(run[-200:]) / len(run[-200:]):.3f}", flush=True)
    if time.time() - saved > 600: m.save_pretrained(OUT); saved = time.time(); print(f"  saved; held out {test():.3f}", flush=True)
m.save_pretrained(OUT); print(f"done: {k} lessons ({k / len(data):.1f} rounds), held out {test():.3f}", flush=True)
