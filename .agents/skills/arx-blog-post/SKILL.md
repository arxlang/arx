---
name: arx-blog-post
description:
  Draft, revise, or review ArxLang blog posts with a clear technical story,
  runnable examples, reproducible benchmarks, and a verified DoukiMD layout.
---

# Write an ArxLang blog post

Use the
[Beijing air-quality post](../../../docs/blog/beijing-air-quality-with-arx/index.md)
and its
[benchmark guide](../../../docs/blog/beijing-air-quality-with-arx/benchmarks.md)
as a working example. Adapt the structure to the reader and topic.

## Build a story around one question

- Identify the reader, the problem they face, and what they can do after
  reading. Open with a concrete question or observation. The Beijing article
  starts from a CSV that records every hour and asks how many of those hours
  have a PM2.5 measurement.
- Carry the same dataset or example from setup through the result. Introduce
  each Arx feature when it helps answer the question. If a section needs a
  different scenario, check whether it belongs in a separate post.
- Give the post a title that says what the reader will learn. Use headings that
  describe the next task or finding. Put the result, its units, and its scope
  close to the code or table that produced it. Explain technical terms when they
  first matter. Use a chart when the shape of the data matters and a table when
  readers need exact values. Label chart axes and units, and give images
  meaningful alt text.
- Verify language and ecosystem claims against the release or commit the article
  uses. Link to guides for API detail and to issues for proposed features. Close
  with a concrete experiment, result, or action the reader can take.

## Keep the article and its files together

- Put the article at `docs/blog/<slug>/index.md`. Use a short, stable slug in
  lowercase with hyphens. Keep runnable `.x` files, reference programs, and
  post-specific assets in that directory. Put longer reproduction instructions
  in `benchmarks.md` alongside the article when they would interrupt the story.
- Add the dated entry to [the blog index](../../../docs/blog/index.md) and the
  article to the Blog sidebar in
  [the DoukiMD configuration](../../../doukimd.yaml). Prefer relative links to
  docs pages and files. For files readers should be able to download from the
  rendered site, add narrow docs-relative patterns to `assets` and link to the
  files from the article or guide.
- Choose an input readers can obtain and run on an ordinary machine. For a
  public dataset, use a stable source, give attribution and license details, and
  state the size and any preprocessing. Where practical, show a download command
  and let readers fetch the input locally.
- Give the version, prerequisites, working directory, commands, and expected
  output. Label excerpts and link to the complete programs. Keep runnable
  examples in sync with any copies in the article. Follow the
  [Arx source style](../arx-code-style/SKILL.md) and
  [Douki docstring conventions](../douki-docstrings/SKILL.md). Use a
  four-backtick outer fence when a complete Arx snippet contains a
  triple-backtick docstring.

## Measure workloads readers can reproduce

- Benchmark operations from the post when performance helps answer the reader's
  question. Use equivalent inputs, operations, and settings across
  implementations. Check outputs before timing, including relevant schemas,
  nulls, or compressed output.
- For command-line workloads, build the programs and fetch inputs before
  measuring. Use repeated runs with warmups and report median wall time. Name
  what the measurement includes, such as process startup, imports, parsing, and
  warm-cache I/O. Measure individual stages directly with a monotonic clock or
  profiler. Report a load-only median as its own result when it gives context
  for the other commands.
- Record versions, hardware, OS, run counts, and flags that affect the result.
  Show enough commands and source for someone else to reproduce the run.
  Interpret the numbers for the workload measured, including shared backends or
  runtime costs where they affect the comparison.

## Check the post before review

Run the new or changed examples from the documented setup and compare their
outputs to the claims in the post. Run `makim docs.build` and check the rendered
index, article, code fences, and source links. Run
`pre-commit run prettier --all-files` for formatting. If a release, toolchain,
or data source is unavailable, describe which checks are still needed and keep
the corresponding claims tentative.
