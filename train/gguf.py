"""gguf.py -- writes a Qwen2 model folder as one GGUF file in Q8_0, which Ollama's CPU engine reads."""
import json, os, struct
import numpy as np, torch
from safetensors import safe_open

def s(x): b = x.encode("utf-8"); return struct.pack("<Q", len(b)) + b
def val(v):
    if isinstance(v, str): return struct.pack("<I", 8) + s(v)
    if isinstance(v, bool): return struct.pack("<IB", 7, v)
    if isinstance(v, int): return struct.pack("<II", 4, v)
    if isinstance(v, float): return struct.pack("<If", 6, v)
    if isinstance(v[0], str): return struct.pack("<IIQ", 9, 8, len(v)) + b"".join(map(s, v))
    return struct.pack("<IIQ", 9, 5, len(v)) + np.array(v, "<i4").tobytes()

def q8(a):
    """blocks of 32: a half-float scale, then 32 signed bytes"""
    x = a.reshape(-1, 32); d = np.abs(x).max(1) / 127; q = np.rint(x / np.where(d == 0, 1, d)[:, None]).astype("<i1")
    out = np.empty(len(x), dtype=[("d", "<f2"), ("q", "<i1", 32)]); out["d"] = d; out["q"] = q; return out.tobytes()

NAMES = {"self_attn.q_proj": "attn_q", "self_attn.k_proj": "attn_k", "self_attn.v_proj": "attn_v", "self_attn.o_proj": "attn_output", "mlp.gate_proj": "ffn_gate", "mlp.up_proj": "ffn_up", "mlp.down_proj": "ffn_down",
         "input_layernorm": "attn_norm", "post_attention_layernorm": "ffn_norm"}
def rename(k):
    if k.startswith("model.embed_tokens"): return "token_embd.weight"
    if k == "model.norm.weight": return "output_norm.weight"
    if k == "lm_head.weight": return "output.weight"
    _, _, n, rest = k.split(".", 3); mid, end = rest.rsplit(".", 1); return f"blk.{n}.{NAMES[mid]}.{end}"

def write(folder, out, base):
    """folder: the merged weights; base: the original model, for its config and tokenizer"""
    c = json.load(open(base + "/config.json")); tk = json.load(open(base + "/tokenizer.json"))
    tokens = [f"[PAD{i}]" for i in range(c["vocab_size"])]; types = [5] * len(tokens)
    for t, i in tk["model"]["vocab"].items(): tokens[i] = t; types[i] = 1
    for t in tk["added_tokens"]: tokens[t["id"]] = t["content"]; types[t["id"]] = 3 if t["special"] else 4
    merges = [m if isinstance(m, str) else " ".join(m) for m in tk["model"]["merges"]]
    meta = {"general.architecture": "qwen2", "general.name": "CocoCode", "general.file_type": 7, "general.quantization_version": 2, "qwen2.block_count": c["num_hidden_layers"], "qwen2.context_length": c["max_position_embeddings"],
            "qwen2.embedding_length": c["hidden_size"], "qwen2.feed_forward_length": c["intermediate_size"], "qwen2.attention.head_count": c["num_attention_heads"], "qwen2.attention.head_count_kv": c["num_key_value_heads"],
            "qwen2.rope.freq_base": float(c["rope_theta"]), "qwen2.attention.layer_norm_rms_epsilon": float(c["rms_norm_eps"]), "tokenizer.ggml.model": "gpt2", "tokenizer.ggml.pre": "qwen2", "tokenizer.ggml.tokens": tokens,
            "tokenizer.ggml.token_type": types, "tokenizer.ggml.merges": merges, "tokenizer.ggml.eos_token_id": 151645, "tokenizer.ggml.padding_token_id": 151643, "tokenizer.ggml.bos_token_id": 151643, "tokenizer.ggml.add_bos_token": False}
    with safe_open(folder + "/model.safetensors", "pt") as f:
        keys = [k for k in f.keys() if not (k == "lm_head.weight" and c.get("tie_word_embeddings"))]; info = b""; at = 0
        for k in keys:
            sh = f.get_slice(k).get_shape(); n = int(np.prod(sh)); two = len(sh) == 2; size = n // 32 * 34 if two else n * 4
            info += s(rename(k)) + struct.pack("<I", len(sh)) + b"".join(struct.pack("<Q", d) for d in reversed(sh)) + struct.pack("<IQ", 8 if two else 0, at); at += (size + 31) // 32 * 32
        with open(out, "wb") as o:
            o.write(b"GGUF" + struct.pack("<IQQ", 3, len(keys), len(meta)) + b"".join(s(k) + val(v) for k, v in meta.items()) + info); o.write(bytes(-o.tell() % 32))
            for k in keys:
                a = f.get_tensor(k).to(torch.float32).numpy(); b = q8(a) if a.ndim == 2 else a.astype("<f4").tobytes(); o.write(b + bytes(-len(b) % 32))
