"""Throughput, goodput and secret-key rate for the Q=5% mask candidates.

Three different numbers get called "throughput" in this project and they are
not the same, so all three are computed here side by side:

  raw      successful frames only, E3's formula: n_key / (CYCLES_FIXED +
           avg_iters_ok * CYCLES_PER_ITER) -- what the decoder does when it
           works, and what REQ-PERF-04 has been quoted against.

  goodput  charges the failed frames their full I_max of 32 iterations and
           credits them nothing, which is what a real link gets. Identical to
           raw when FER = 0.

  secret   goodput times (1 - f*h(Q) - h(Q)), the asymptotic BB84 secret
           fraction. This is the number E3 argued the operating point should
           be chosen on.
"""

import math

CYCLES_PER_ITER = 11_227   # r700 chunked - the RTL that is implemented (stage 11)
CYCLES_FIXED = 617         # intercept of the regression measured off the RTL run
F_CLK = 125e6
MAX_ITERS = 32
QBER = 0.05


def h(q: float) -> float:
    return -q * math.log2(q) - (1 - q) * math.log2(1 - q)


HQ = h(QBER)

# name, rate, f, FER, avg_iters_ok, n_key  -- measured at 1,000 frames, seed 11
ROWS = [
    ("m0s96",   0.630, 1.297, 0.0100, 14.6, 53248),
    ("m0s125",  0.602, 1.394, 0.0000,  8.6, 49536),
    ("m0s128",  0.599, 1.405, 0.0000,  8.2, 49152),
    ("m0s160",  0.562, 1.533, 0.0000,  6.1, 45056),
    ("m16s125", 0.628, 1.303, 0.1070, 18.9, 47488),
]

print(f"h(Q={QBER}) = {HQ:.4f}, I_max = {MAX_ITERS}, f_clk = {F_CLK/1e6:.0f} MHz\n")
hdr = (f"{'mask':<9}{'rate':>7}{'f':>7}{'FER':>8}{'iters':>7}"
       f"{'n_key':>8}{'raw':>8}{'goodput':>9}{'sec.frac':>10}{'secret':>8}")
print(hdr)
print("-" * len(hdr))

for name, rate, f, fer, iters, n_key in ROWS:
    cyc_ok = CYCLES_FIXED + iters * CYCLES_PER_ITER
    raw = n_key / (cyc_ok / F_CLK) / 1e6

    # A failed frame runs to I_max and produces nothing.
    cyc_avg = CYCLES_FIXED + ((1 - fer) * iters + fer * MAX_ITERS) * CYCLES_PER_ITER
    goodput = (1 - fer) * n_key / (cyc_avg / F_CLK) / 1e6

    sec_frac = max(0.0, 1 - f * HQ - HQ)
    print(f"{name:<9}{rate:>7.3f}{f:>7.3f}{fer*100:>7.2f}%{iters:>7.1f}"
          f"{n_key:>8}{raw:>8.1f}{goodput:>9.1f}{sec_frac:>10.4f}"
          f"{goodput*sec_frac:>8.1f}")

print()
cand = next(r for r in ROWS if r[0] == "m0s125")
inc = next(r for r in ROWS if r[0] == "m16s125")


def goodput_of(r):
    _, _, f, fer, iters, n_key = r
    cyc = CYCLES_FIXED + ((1 - fer) * iters + fer * MAX_ITERS) * CYCLES_PER_ITER
    return (1 - fer) * n_key / (cyc / F_CLK) / 1e6


def secret_of(r):
    return goodput_of(r) * max(0.0, 1 - r[2] * HQ - HQ)


print(f"candidate vs incumbent, goodput: {goodput_of(cand):.1f} vs "
      f"{goodput_of(inc):.1f} Mbit/s  ({goodput_of(cand)/goodput_of(inc):.2f}x)")
print(f"candidate vs incumbent, secret:  {secret_of(cand):.1f} vs "
      f"{secret_of(inc):.1f} Mbit/s  ({secret_of(cand)/secret_of(inc):.2f}x)")
print()
print(f"REQ-PERF-04 floor 50 Mbit/s: candidate raw "
      f"{cand[5]/((CYCLES_FIXED + cand[4]*CYCLES_PER_ITER)/F_CLK)/1e6:.1f}, "
      f"goodput {goodput_of(cand):.1f} -> both clear")
# 0 failures in 1,000 frames: 95% upper bound is 3/n (rule of three)
print(f"FER 0/1000 -> 95% upper bound {3/1000:.4f} = {3/1000*100:.2f}%, "
      f"clears REQ-PERF-03's 1% ceiling; cannot resolve the 0.1% stretch")
