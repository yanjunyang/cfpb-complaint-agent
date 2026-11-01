"""Chroma: behaviour of a `where` filter combined with `n_results`.

Questions:
- When fewer records match the filter than `n_results`, how many are returned?
- When the filter is narrow and the matching records are far from the query
  vector, does the filtered HNSW search miss any of them?

Uses random vectors (no embedding model), so only filtering behaviour is tested.
"far" scenario: non-matching records are clustered around the query vector and
matching records are placed in the opposite direction -- the worst case for a
filtered HNSW graph traversal.
"""
import time

import chromadb
import numpy as np

DIM = 384


def run(n, hits, n_results, far, seed=0):
    rng = np.random.default_rng(seed) # NumPy random-number generator
    q = rng.normal(size=DIM)
    q /= np.linalg.norm(q)
    vecs = rng.normal(size=(n, DIM)) * 0.3
    is_hit = np.zeros(n, dtype=bool)
    is_hit[rng.choice(n, hits, replace=False)] = True
    if far:
        vecs[~is_hit] += q    # non-matching: close to the query
        vecs[is_hit] -= q     # matching: opposite direction

    client = chromadb.EphemeralClient()
    name = f"t_{n}_{hits}_{int(far)}_{seed}"
    col = client.create_collection(name, embedding_function=None)
    for s in range(0, n, 5000):
        e = min(s + 5000, n)
        col.add(
            ids=[str(i) for i in range(s, e)],
            embeddings=vecs[s:e].tolist(),
            metadatas=[{"company": "A" if is_hit[i] else "B"} for i in range(s, e)],
        )

    t = time.perf_counter()
    r = col.query(query_embeddings=[q.tolist()], n_results=n_results,
                  where={"company": "A"}) # asks Chroma for the nearest stored vectors to q
    ms = (time.perf_counter() - t) * 1000
    got = r["ids"][0]

    # Exact answer: brute-force L2 distance over the matching set (Chroma's default space is l2)
    hit_idx = np.where(is_hit)[0]
    d = np.linalg.norm(vecs[hit_idx] - q, axis=1)
    exact = [str(i) for i in hit_idx[np.argsort(d)][:n_results]]
    recall = len(set(got) & set(exact)) / len(exact)

    plain = len(col.query(query_embeddings=[q.tolist()], n_results=n_results)["ids"][0])
    client.delete_collection(name)
    print(f"n={n:>7} hits={hits:>3} n_results={n_results} far={far!s:5} | "
          f"unfiltered returned {plain:>2} | filtered returned {len(got):>2} / expected {len(exact):>2} | "
          f"recall {recall:.2f} | {ms:.0f} ms")


if __name__ == "__main__":
    print("chromadb", chromadb.__version__)
    for n in (100, 10_000, 100_000):
        run(n, hits=5, n_results=10, far=False)
        run(n, hits=5, n_results=10, far=True)
    # More matches than n_results: check whether the returned 10 are the true top 10
    run(100_000, hits=50, n_results=10, far=True)
    run(100_000, hits=500, n_results=10, far=True)