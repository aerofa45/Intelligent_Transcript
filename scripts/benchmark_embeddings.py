import argparse
import statistics
import time

from app.services.embeddings import _local_embedding


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--iterations", type=int, default=1000)
    parser.add_argument("--dimensions", type=int, default=1536)
    args = parser.parse_args()
    sample = "recurrence relation master theorem divide and conquer algorithm complexity"
    timings = []
    for _ in range(args.iterations):
        started = time.perf_counter()
        _local_embedding(sample, args.dimensions)
        timings.append((time.perf_counter() - started) * 1000)
    print(f"iterations={args.iterations}")
    print(f"mean_ms={statistics.mean(timings):.4f}")
    print(f"p95_ms={statistics.quantiles(timings, n=20)[18]:.4f}")


if __name__ == "__main__":
    main()
