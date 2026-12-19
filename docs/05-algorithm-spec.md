# 05 — Algorithm Specification (Golden Reference)

| Version | 0.2.1 (draft), 16 Dec 2026 |
|---|---|
| Status | Normative for the L1/L2 models and the RTL. Parameters marked **TBC** are fixed by E2 (quantisation) and [06](06-ldpc-code-design.md) (code design). |

> **Rule:** if the RTL and this document disagree, one of them is wrong. Fix it here first, bump the version, then change the code. Models and RTL cite the section numbers they implement.

The words **MUST**, **SHOULD** and **MAY** are used as in RFC 2119.

---

## 1. Scope

This document defines, bit-exactly:

1. LDPC syndrome reconciliation with rate adaptation (§3).
2. Error verification (§4).
3. Toeplitz privacy amplification (§5).
4. PS-side rate selection (§6).

Sifting, parameter estimation, the finite-key length computation and authentication are defined in [04-system-model](04-system-model.md).

## 2. Conventions

| Item | Convention |
|---|---|
| Bit indexing | Frames and blocks are sequences $b_0, b_1, \dots$ Index 0 is the first bit. |
| Word packing | Bit $j$ is stored in 64-bit word $\lfloor j/64\rfloor$, at bit position $j \bmod 64$ (**LSB-first**). Lengths that aren't multiples of 64 are zero-padded in the last word. |
| Arithmetic on bits | Addition is XOR (⊕), multiplication is AND. All matrix/vector products are over GF(2). |
| LLR sign | $L > 0$ favours bit 0; $L < 0$ favours bit 1. Hard decision: $\hat{x} = 1 \iff L < 0$ (so $L = 0 \Rightarrow 0$). |
| $\operatorname{sign}(v)$ | $+1$ if $v \ge 0$, else $-1$ |
| Signed integers | Two's complement, width $W$. Symmetric range $[-M_W, +M_W]$ with $M_W = 2^{W-1}-1$. The value $-2^{W-1}$ MUST never be produced. |
| $\operatorname{sat}_W(v)$ | $\min(\max(v, -M_W), +M_W)$ |
| Right shift | $v \gg k$ on a **non-negative** integer is $\lfloor v / 2^k \rfloor$ |

### 2.1 Fixed-point parameters

| Parameter | Meaning | Default | Status |
|---|---|---|---|
| `W_CH` | Channel-LLR magnitude width (signed) | 5 → $M = 15$ | Provisional |
| `W_MSG` | Check-to-variable message width | 6 → $M = 31$ | **Confirmed by E2**: 5 bits collapses, 7 gains nothing |
| `W_APP` | A-posteriori LLR width | 8 → $M = 127$ | **E2**: 7 bits already matches float; 8 keeps one bit of margin |
| $\Delta$ | LLR quantisation step | 0.25 | **Confirmed by E2**: 0.5 is worse, 0.125 gains nothing |
| $\alpha$ | Normalisation factor | 0.75, implemented as $(v\gg1)+(v\gg2)$ | **Confirmed by E2**: 0.5 and 1.0 are both worse; 0.875 ties but costs more |


> E2 was run on the baseline M2 code (n = 4,096), not the final code set — see [results/e2_quantisation](../results/e2_quantisation/README.md). Re-run it on the M3 code before freezing these widths in RTL.
## 3. Reconciliation

### 3.1 Code representation (QC-LDPC)

The mother code is defined by a base matrix $B$ of size $m_b \times n_b$ and a lifting size $Z$. Then $n = n_b Z$ and $m = m_b Z$.

- $B[r,c] = -1$ means an all-zero $Z\times Z$ block.
- $B[r,c] = k \in [0, Z-1]$ means the block $P^k$, where $P^k$ has ones exactly at $(i, (i+k) \bmod Z)$ for $i = 0,\dots,Z-1$.

So check $r Z + i$ connects to variable $c Z + ((i + B[r,c]) \bmod Z)$ for every $c$ with $B[r,c] \ne -1$.

**Structural constraint (MUST):** every non-negative entry of $B$ is a *single* circulant. Consequently, within one block row (a **layer**), each variable node connects to at most one check. This makes the $Z$ checks of a layer independent, so processing them in parallel gives *exactly* the same result as processing them serially. The RTL relies on this for bit-exactness.

**Neighbour order:** for check $i$ in layer $r$, its neighbours $\mathcal{N}(i)$ are listed in increasing base-column index $c$. This order defines tie-breaking in §3.6.

### 3.2 Syndrome computation (Alice)

Given the full $n$-bit word $w$ (§3.3), Alice computes $s_i = \bigoplus_{j \in \mathcal{N}(i)} w_j$ for $i = 0,\dots,m-1$ and sends $s$ ($m$ bits).

### 3.3 Rate adaptation (puncturing and shortening)

A **rate mask** with id `mask_id` defines two disjoint position sets $\mathcal{P}$ (punctured, size $p$) and $\mathcal{S}$ (shortened, size $s$). They are tabulated in [06](06-ldpc-code-design.md). The key positions are $\mathcal{K} = \{0..n-1\} \setminus (\mathcal{P} \cup \mathcal{S})$, with $n_{key} = n - p - s$.

**Alice builds $w$:**
- Key bits $x_A$ fill $\mathcal{K}$ in increasing position order.
- $w_j$ for $j \in \mathcal{P}$ is a fresh **private** uniformly random bit.
- $w_j = 0$ for $j \in \mathcal{S}$.

**Bob initialises LLRs:**

| Position | Initial $L_j$ |
|---|---|
| $j \in \mathcal{K}$ | $+A$ if $y_j = 0$, else $-A$ (§3.4) |
| $j \in \mathcal{P}$ | $0$ |
| $j \in \mathcal{S}$ | $+M_{W\_APP}$ (known 0) |

Effective rate: $R = (R_0 - \sigma)/(1 - \pi - \sigma)$ with $\pi = p/n$ and $\sigma = s/n$.

### 3.4 Channel LLR quantisation

The PS computes, from $\hat{Q}$:

$$L_{ch} = \ln\frac{1-\hat{Q}}{\hat{Q}},\qquad A = \min\!\left(M_{W\_CH},\ \max\!\left(1,\ \operatorname{round}(L_{ch}/\Delta)\right)\right)$$

`round` is round-half-away-from-zero. $A$ is written to the accelerator per frame (see [08](08-interfaces-regmap.md)). The L1 float model uses $L_{ch}$ directly.

### 3.5 Leakage accounting

Per frame, the disclosed information is

$$\lambda_{frame} = \begin{cases} m - p + t & \text{if the columns of } H \text{ indexed by } \mathcal{P} \text{ are linearly independent over GF(2)} \\ m + t & \text{otherwise (conservative)} \end{cases}$$

where $t = 64$ is the verification tag length (§4). *Reasoning:* the syndrome reveals $m$ bits about $w$. When the punctured columns have full rank, the $p$ private random fill bits hide $p$ of those bits. The rank condition MUST be checked once per mask during code design and recorded in [06](06-ldpc-code-design.md).

### 3.6 Decoding: layered normalized min-sum (L2, bit-true)

**State:** APP values $L_j$ (`W_APP` bits) for $j = 0..n-1$, and messages $R_{ij}$ (`W_MSG` bits) for every edge, all initially $0$ except $L_j$ from §3.3.

```text
for it = 1 .. I_max:
    for r = 0 .. m_b-1:                       # layer order: natural (TBC in 06)
        for each check i in layer r:          # Z checks; order irrelevant (§3.1)
            for j in N(i):                    # neighbour order (§3.1)
                T[j]  = sat_APP( L[j] - R[i][j] )
                a[j]  = min( |T[j]|, M_MSG )
            sgn  = (-1)^s[i] * prod_j sign(T[j])
            idx  = first j in N(i) order with a[j] == min_j a[j]
            min1 = a[idx]
            min2 = min_{j != idx} a[j]
            for j in N(i):
                mag      = min2 if j == idx else min1
                Rn       = sgn * sign(T[j]) * norm(mag)      # norm(v) = (v>>1)+(v>>2)
                R[i][j]  = Rn
                L[j]     = sat_APP( T[j] + Rn )
    x_hat[j] = 1 if L[j] < 0 else 0,  for all j
    if H x_hat == s:  return (success, it, x_hat)
return (failure, I_max, x_hat)
```

Notes (normative):

1. `sgn * sign(T[j])` equals the product of the signs of all *other* neighbours, times $(-1)^{s_i}$. This is the syndrome-aware check update.
2. Early termination is evaluated **only at iteration boundaries**, so every implementation stops on the same iteration.
3. An implementation MAY store check messages in compressed form (min1, min2, idx, sign bits) if it reproduces $R_{ij}$ exactly.
4. **Output:** $\hat{x}_{key}$, the bits of $\hat{x}$ at positions $\mathcal{K}$ in increasing order; `iters` = `it`; `ok` = success flag.

### 3.7 Floating-point reference (L1)

Same as §3.6 with real numbers: $L_j$ initialised with $\pm L_{ch}$; $\pm\infty$ (or a large constant, 1e3) at $\mathcal{S}$; no saturation; `norm(v)` = $\alpha v$ with real $\alpha$. L1 MAY also provide sum-product decoding as a performance reference:

$$R_{ij} = (-1)^{s_i}\, 2\tanh^{-1}\!\Big(\prod_{j' \in \mathcal{N}(i)\setminus j}\tanh(T_{j'}/2)\Big).$$

## 4. Error verification

For each frame that decodes successfully, Alice draws a public seed $v$ of $n_{key} + t - 1$ bits (**after** Bob reports decoding). Both parties compute a $t = 64$-bit Toeplitz tag:

$$\text{tag}_i = \bigoplus_{j=0}^{n_{key}-1} v_{i+j}\, x_j,\qquad i = 0,\dots,t-1$$

Alice uses $x = x_A$ and Bob uses $x = \hat{x}_{key}$. Alice sends $\text{tag}^A$. If $\text{tag}^A \ne \text{tag}^B$, the frame MUST be discarded.

- Toeplitz hashing is 2-universal, so for $\hat{x}_{key} \ne x_A$, $\Pr[\text{tags equal}] \le 2^{-t}$.
- Over a block of $K$ frames, $\varepsilon_{cor} \le K \cdot 2^{-64}$. Example: $K = 153$ frames (≈ 10⁷ bits) gives ≈ 8.3 × 10⁻¹⁸, well below $10^{-12}$.
- The tag reuses the §5 datapath with $\ell = t$ (contribution C3). A polynomial hash over GF(2⁶⁴) is an alternative, to be evaluated in an ADR.

## 5. Privacy amplification

**Input:** block $X$ of $N$ bits, the concatenation of $\hat{x}_{key}$ (Bob) or $x_A$ (Alice) over the kept frames, in frame-sequence order.
**Seed:** public $\tau$ of $N + \ell - 1$ bits, drawn by Alice after verification.
**Output:** $k$ of $\ell$ bits,

$$k_i = \bigoplus_{j=0}^{N-1} \tau_{i+j}\, X_j,\qquad i = 0,\dots,\ell-1.$$

Equivalently, $k$ is a window of the GF(2) polynomial product $\tau(z)\cdot X^{rev}(z)$. Any implementation (direct, word-parallel, FFT/NTT) MUST produce identical bits. $\ell$ comes from [04 §5](04-system-model.md#5-finite-key-secret-key-length). A modified-Toeplitz variant $[I_\ell \mid T']$ (seed $N-1$ bits) MAY be added later behind a mode flag; it is not the default.

## 6. Rate selection (PS)

**Input:** $\hat{Q}$, and the mask table of [06](06-ldpc-code-design.md).

A mask is **eligible** for $\hat{Q}$ when both of the following hold:

1. its design QBER satisfies $Q_d \ge \hat{Q}$; **and**
2. it is **qualified** under §6.1 — its frame error rate is known, at adequate sample size, to meet REQ-PERF-03.

The PS MUST select, among the eligible masks, the one with the **lowest leakage**. If no mask is eligible — because $\hat{Q}$ exceeds every $Q_d$, or because no mask at that $\hat{Q}$ is qualified — the frame MUST NOT be reconciled and the block is aborted.

The eligibility test is evaluated **offline, when the mask table is built**. At run time the PS performs a table lookup; it does not measure frame error rates.

### 6.1 Qualifying a mask

A mask MUST NOT be marked qualified on a point estimate of its frame error rate. Each row of the mask table MUST carry the number of frames $n$ over which its FER was measured and the number of failures $k$ observed, and qualification MUST be decided on the **95% upper confidence bound**:

| Observation | Upper bound on FER |
|---|---|
| $k = 0$ | $3/n$ (rule of three) |
| $k > 0$ | $\left(k + 2\sqrt{k}\right)/n$ |

A mask is qualified when that bound is $\le 10^{-2}$, REQ-PERF-03's ceiling.

$n \ge 1{,}000$ is REQUIRED, matching REQ-VER-01's sample size. ($k = 0$ would clear $10^{-2}$ at $n \ge 300$, but no smaller sample may be used: a mask whose true FER is just under the ceiling needs the larger $n$ to be distinguished from one just over it.)

Worked, from [results/q05_operating_point](../results/q05_operating_point/README.md) at $\hat{Q}$ = 5%:

| Mask | $n$ | $k$ | Point FER | Upper bound | Qualified | Leakage rank |
|---|---|---|---|---|---|---|
| `m0s125` | 1,000 | 0 | 0.00% | **0.30%** | ✅ | 1st of qualified |
| `m0s128` | 1,000 | 0 | 0.00% | 0.30% | ✅ | 2nd |
| `m0s160` | 1,000 | 0 | 0.00% | 0.30% | ✅ | 3rd |
| `m0s96` | 1,000 | 10 | 1.00% | **1.63%** | ❌ | — |
| `m16s125` | 1,000 | 107 | 10.70% | 12.77% | ❌ | — |

`m0s96` is the case the bound exists for: its point estimate sits exactly *on* the ceiling and a point-estimate rule would admit it. `m16s125`, the mask this rule previously selected, is excluded by an order of magnitude.

Lowest leakage among the qualified masks selects **`m0s125`**, which is the project's Q = 5% operating point.

### 6.2 Why this rule changed (v0.2, 15 Dec 2026)

Version 0.1 read, in full:

> Given $\hat{Q}$, the PS selects the mask with the **lowest leakage** among masks whose design QBER $Q_d \ge \hat{Q}$.

It contained **no frame-error-rate term at all**, and lowest leakage means highest rate, so the rule actively preferred the mask least likely to decode. At Q = 5% it chose rate 0.628 over rate 0.602 — a mask with a **10.7% frame error rate** over one with none.

Three failures compounded, and §6.1 is aimed at all three:

| Failure | Where | Fix |
|---|---|---|
| No FER constraint in the normative rule | this section, v0.1 | eligibility condition 2 |
| The implementation used FER ≤ **0.10**, a decade looser than REQ-PERF-03 | `scripts/sweep_c1.py --fer-target` default | the ceiling is now named as REQ-PERF-03's $10^{-2}$ |
| Candidates were judged on **25 frames** (C1), and later **40** (E3) — neither able to resolve $10^{-2}$ | `results/c1_rate_adaptation`, `results/e3_throughput_tradeoff` | $n \ge 1{,}000$ REQUIRED |

A 25-frame sample expects 0.25 failures at a 1% frame error rate, and a 40-frame sample 0.4. Both read zero far more often than not, which is exactly what happened: two separate masks — `m16s125` at 9.4% and `m0s96` at 1.00% — passed small-sample screening and failed at 1,000 frames.

> **Not adopted, and the ground for that is now weaker (16 Dec 2026).** [E3](../results/e3_throughput_tradeoff/README.md) proposed selecting on *secret key rate* rather than on leakage. This revision deferred it as "a change of objective, not a correctness fix". Measurement at Q = 2% and Q = 6% shows §6.1 resolves only one of the three points ver01 flagged ([q02_q06_operating_points](../results/q02_q06_operating_points/README.md)): both of those incumbents **pass** the §6.1 filter at 0.65% and 0.48%, so leakage minimisation runs and still selects them — giving **2.3× and 1.6× less secret key** than the best qualified mask at the same QBER. The cause is structural: leakage is $m - p$, so puncturing *lowers* leakage by construction, and punctured masks are the ones that decode worst. The objective is aligned with the failure mode, and no tightening of the FER filter changes that, because these incumbents genuinely decode. §6.1 remains necessary — it is what excluded the 10.7% mask at Q = 5% — but it is **not sufficient**. Changing the objective is still a decision about what the system optimises and is not taken here; the evidence for taking it is now on the record.

## 7. Test vectors

The M2/M3 models MUST generate test vectors in `model/tv/`:

| Set | Content |
|---|---|
| TV-SYN | Random $w$ → $s$ for every mask |
| TV-DEC | $(y, s, \text{mask}, A)$ → $(\hat{x}_{key}, \text{iters}, \text{ok})$ from L2, ≥ 1,000 per (QBER, mask) point |
| TV-VER | $(x, v)$ → tag |
| TV-PA | $(X, \tau, \ell)$ → $k$, including $N$ not a multiple of 64 |

Files are packed per §2 and stored as hex, one 64-bit word per line (LSB-first), with a JSON header giving parameters and the RNG seed.

## Change log

| Version | Date | Change |
|---|---|---|
| 0.1 | 2026-09-21 | Initial draft |
| 0.2 | 2026-12-15 | §6 rate selection: masks must now be **qualified** on a 95% upper confidence bound on measured FER at $n \ge 1{,}000$ frames before leakage is minimised over them. v0.1 had no FER term, so the rule preferred the mask least likely to decode and selected a 10.7%-FER mask at Q = 5%. New §6.1 (qualification) and §6.2 (why). Objective unchanged — E3's secret-key-rate proposal is recorded as open, not adopted |
| 0.2.1 | 2026-12-16 | §6.2: records that §6.1 is necessary but **not sufficient**. At Q = 2% and Q = 6% the punctured incumbents pass the FER filter, so leakage minimisation still selects them, at 2.3× and 1.6× less secret key than the best qualified mask. Leakage is $m - p$, so puncturing lowers leakage by construction and the objective prefers the masks that decode worst. No rule change — the deferral of E3's objective stands, with its justification corrected |
