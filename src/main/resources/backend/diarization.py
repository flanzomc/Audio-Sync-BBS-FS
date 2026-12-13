"""Pure logic for Audio Sync: windows, smoothing, segments, colours and speaker counting.

Nothing here needs a model file, so it is fully unit-tested without downloads.
"""
import colorsys
import numpy as np

FLAG_FRACTION = 0.12    # the least-sure share of sections that gets flagged for a quick check
FLAG_LIMIT = 40
MIN_SILHOUETTE = 0.15   # below this, no split into several voices is convincing: answer "one voice"


def normalize(v):
    v = np.asarray(v, dtype=np.float32)
    norm = np.linalg.norm(v)
    if not np.isfinite(v).all() or norm < 1e-8:
        raise ValueError("Invalid voice embedding")
    return v / norm


def speech_windows(regions, window=1.0, stride=0.2):
    """Cut each speech region into overlapping windows. Returns (windows, region_sizes)."""
    out, sizes = [], []
    for start, end in regions:
        if end - start <= window:
            out.append((float(start), float(end)))
            sizes.append(1)
            continue
        t, n = float(start), 0
        while t + window < end - 1e-9:
            out.append((t, t + window))
            n += 1
            t += stride
        out.append((float(end) - window, float(end)))
        sizes.append(n + 1)
    return out, sizes


def ward_labels(embeddings, k, max_points=6000):
    """Ward clustering. Very long audio is clustered on an even subsample, then every
    window is given to the nearest cluster centre."""
    from scipy.cluster.hierarchy import linkage, fcluster
    data = np.asarray(embeddings, dtype=np.float32)
    n = len(data)
    if k <= 1 or n <= 1:
        return np.zeros(n, dtype=int)
    k = min(k, n)
    pick = np.arange(n) if n <= max_points else np.unique(np.linspace(0, n - 1, max_points).astype(int))
    labels = fcluster(linkage(data[pick], method="ward"), k, criterion="maxclust") - 1
    centers = np.stack([data[pick][labels == c].mean(0) for c in range(k) if (labels == c).any()])
    centers /= np.linalg.norm(centers, axis=1, keepdims=True)
    return np.argmax(data @ centers.T, axis=1)


def silhouette(embeddings, labels, max_points=1500):
    data = np.asarray(embeddings, dtype=np.float32)
    n = len(data)
    if n > max_points:
        keep = np.unique(np.linspace(0, n - 1, max_points).astype(int))
        data, labels = data[keep], np.asarray(labels)[keep]
    ks = sorted(set(int(x) for x in labels))
    if len(ks) < 2:
        return -1.0
    dist = 1.0 - data @ data.T
    scores = []
    for i in range(len(data)):
        own = labels == labels[i]
        if own.sum() < 2:
            scores.append(0.0)
            continue
        a = dist[i, own].sum() / (own.sum() - 1)
        b = min(dist[i, labels == c].mean() for c in ks if c != labels[i])
        scores.append((b - a) / max(a, b, 1e-9))
    return float(np.mean(scores))


def estimate_speaker_count(embeddings, max_speakers=10, min_fraction=0.03):
    """Best guess of the number of voices. Only a guess: the caller tells the user so."""
    n = len(embeddings)
    if n < 4:
        return 1
    data = np.stack([normalize(e) for e in embeddings])
    best_k, best = 1, -1.0
    for k in range(2, min(max_speakers, n // 2) + 1):
        labels = ward_labels(data, k)
        sizes = np.bincount(labels, minlength=k)
        if (sizes < max(2, min_fraction * n)).any():
            continue            # a "voice" that is only a few windows is a glitch, not a character
        score = silhouette(data, labels)
        if score > best and score >= MIN_SILHOUETTE:
            best_k, best = k, score
    return best_k


def viterbi_labels(scores, region_sizes, penalty=0.05):
    """Pick the best speaker per window; switching speaker costs `penalty`.
    Every speech region is decoded on its own (silence resets the decision)."""
    scores = np.asarray(scores, dtype=np.float64)
    n, k = scores.shape
    result = np.zeros(n, dtype=int)
    switch = penalty * (1.0 - np.eye(k))
    offset = 0
    for size in region_sizes:
        local = scores[offset:offset + size]
        cost = local[0].copy()
        back = []
        for row in local[1:]:
            candidates = cost[:, None] - switch
            previous = candidates.argmax(axis=0)
            cost = candidates[previous, np.arange(k)] + row
            back.append(previous)
        path = [int(cost.argmax())]
        for previous in reversed(back):
            path.append(int(previous[path[-1]]))
        result[offset:offset + size] = path[::-1]
        offset += size
    return result


def assign_speakers(embeddings, k, region_sizes, penalty=0.05, rounds=2):
    """Cluster, then refine against whole-voice centres with time smoothing.
    Returns (labels, scores) where scores[i, c] is window i's similarity to speaker c."""
    data = np.stack([normalize(e) for e in embeddings])
    labels = ward_labels(data, k)
    k = int(labels.max()) + 1
    scores = None
    for _ in range(rounds + 1):
        centers = []
        for c in range(k):
            members = data[labels == c]
            centers.append(members.mean(0) if len(members) else data.mean(0))
        centers = np.stack(centers)
        centers /= np.linalg.norm(centers, axis=1, keepdims=True)
        scores = data @ centers.T
        labels = viterbi_labels(scores, region_sizes, penalty)
    return labels, scores


def palette(count):
    """Distinct, bright, always-the-same colours (0xRRGGBB) for characters 1..count."""
    colors = []
    for n in range(count):
        r, g, b = colorsys.hsv_to_rgb((0.58 + n * 0.61803398875) % 1, 0.65, 0.95)
        colors.append((round(r * 255) << 16) | (round(g * 255) << 8) | round(b * 255))
    return colors


def build_segments(regions, wins, region_sizes, labels, scores, joined_gap=0.05):
    """Turn per-window labels into coloured sections that follow the original timeline.
    Each window owns the time up to the midpoint with its neighbour. Sections are never
    joined across silence, mirroring hand-made line-by-line colouring."""
    segments, offset = [], 0
    for (start, end), size in zip(regions, region_sizes):
        centers = [(wins[offset + i][0] + wins[offset + i][1]) / 2 for i in range(size)]
        bounds = [start] + [(a + b) / 2 for a, b in zip(centers, centers[1:])] + [end]
        for i in range(size):
            idx = offset + i
            row = scores[idx]
            others = np.delete(row, labels[idx])
            margin = float(row[labels[idx]] - (others.max() if len(others) else 0.0))
            a, b = bounds[i], bounds[i + 1]
            last = segments[-1] if segments else None
            if last and last["speaker"] == int(labels[idx]) and -1e-6 <= a - last["end"] <= joined_gap:
                last["end"] = b
                last["_margins"].append(margin)
            else:
                segments.append({"start": a, "end": b, "speaker": int(labels[idx]), "_margins": [margin]})
        offset += size
    for seg in segments:
        seg["margin"] = float(np.mean(seg.pop("_margins")))
    flag_uncertain(segments)
    return segments


def flag_uncertain(segments, fraction=FLAG_FRACTION, limit=FLAG_LIMIT):
    """Mark the sections whose voice match is weakest. Match strength differs from file to
    file, so this is relative: a short review list instead of a fixed cut-off."""
    for seg in segments:
        seg["uncertain"] = False
    if not segments:
        return segments
    count = max(1, min(limit, int(round(len(segments) * fraction))))
    for seg in sorted(segments, key=lambda s: s["margin"])[:count]:
        seg["uncertain"] = True
    return segments


def order_by_speaking_time(segments):
    """Renumber speakers so Character 1 talks the most. Returns (segments, seconds_per_speaker)."""
    totals = {}
    for s in segments:
        totals[s["speaker"]] = totals.get(s["speaker"], 0.0) + s["end"] - s["start"]
    ranking = sorted(totals, key=lambda sp: -totals[sp])
    remap = {old: new for new, old in enumerate(ranking)}
    for s in segments:
        s["speaker"] = remap[s["speaker"]]
    return segments, [totals[old] for old in ranking]
