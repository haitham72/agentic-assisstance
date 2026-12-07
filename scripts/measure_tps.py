#!/usr/bin/env python3
"""Tokens per second of each loaded model, with and without thinking (real prompt, 4 questions each).
tps = completion tokens / request seconds (includes prompt processing, so it is a lower bound).
Usage: measure_tps.py"""
import sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import llm
from app.prompt import render_prompt
from app.schema import QuerySpec

QUESTIONS = ["Who is the top beneficiary this year?", "How many grants did Ahmed Al Mansoori get till now?",
             "What is Fatima Al Zaabi's grant interval this year?", "How much did we pay last month?"]
schema, system = QuerySpec.model_json_schema(), render_prompt()
models, ok = llm.loaded_models()
print("| Model | Thinking | Questions | Avg completion tokens | Avg seconds | Tokens/s |")
print("|---|---|---|---|---|---|")
for m in models:
    for think in (False, True):
        toks, secs = 0, 0.0
        for q in QUESTIONS:
            body = llm._body([{"role": "system", "content": system}, {"role": "user", "content": q}], schema,
                             3000 if think else 512, m, think)
            t = time.perf_counter()
            j = llm._post(body, 180)
            secs += time.perf_counter() - t
            toks += j["usage"]["completion_tokens"]
        n = len(QUESTIONS)
        print(f"| {m} | {'on (max 3000)' if think else 'off'} | {n} | {toks / n:.0f} | {secs / n:.2f} | {toks / secs:.1f} |")
