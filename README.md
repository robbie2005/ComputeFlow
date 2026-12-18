# ComputeFlow

Local inference dashboard for comparing Ollama models under real system load.
Queue benchmarks while chatting and inspect generation speed, queue delay,
end-to-end service time and host memory availability.

![ComputeFlow running Qwen locally](preview.png)

## Start

Use Python 3.10+ and a running local [Ollama](https://ollama.com/) server.
Run these commands from the repository.

```sh
ollama pull qwen2.5:0.5b
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
python3 -m unittest -v
python3 app.py
```

Open [the dashboard](http://127.0.0.1:8765). Pull another local chat model
to compare it from the selector. Stop the web server with Ctrl+C.

## Architecture

The browser polls a threaded Python HTTP server. A sampling thread records
90 seconds of system CPU and RAM readings via psutil. One inference worker
serializes local Ollama requests, with a maximum of 20 queued jobs.
It prefers the last successful model until the oldest job has waited
15 seconds, then serves the oldest first. Running jobs are never interrupted.

Switching to an unloaded model releases the previous model if still loaded.
Cold loads require available memory of 1.15 times the model file size plus
512 MiB. This heuristic cannot guarantee a fit. Idle expiry is two minutes.
Use a dedicated Ollama instance if unloading could affect other applications.

## Reading results

Run benchmark repeats a fixed prompt at temperature zero with 2048 context
tokens and a 128-token output cap. Tokens/s uses Ollama's generated token
count divided by evaluation duration. Service latency includes loading and
prompt processing. Queue delay is separate. Compare repeated runs and record
cold starts separately. Five runs of Qwen 2.5 0.5B on a 16 GiB Apple Silicon
Mac produced 194–210 tokens/s. This measures decoding speed, not accuracy,
GPU utilization or speedup from scheduling.

SQLite stores successful run metrics in metrics.db. History shows the newest
100 rows and charts up to 30 matching benchmarks within that window.
Chat forwards up to four previous messages. The server retains the last 30
completed jobs in memory, including replies accessible to local clients.
For a single trusted user only. Keep both servers on loopback.
