# Compiling Psibase

This trial covers the repository inventory and two semantic jobs at 5beda8b. The semantic jobs trace account switching and recovery. The broader model in the parent directory is a separate curated example. No PR workflow or external model service is enabled by this trial.

## Reproduce the result locally

Use Python 3.11 or newer, Git, the requirements in the parent directory, and a local Psibase repository containing the pinned commit. Run from the extracted atlas directory. Set REPO to the path of the target Git checkout.

```sh
REPO=../psibase
python -m pip install -r requirements.txt
python compiler/pipeline.py replay --repo "$REPO" --out ../replay --cache ../atlas.sqlite
python compiler/test_pipeline.py --repo "$REPO"
node compiler/playback.cjs ../replay/compiled/index.html
```

Open ../replay/compiled/index.html. The IR is under compiled/model. Replay reads Git objects, rebuilds inventory, verifies job input hashes, loads the unmodified agent outputs, checks their source anchors, produces the model and compares provenance against the recorded run. A fresh output directory is required. This path uses no agent or TypeScript installation. The pinned extractor fingerprint includes the versions in requirements.txt.

## Run a new compilation

```sh
python compiler/pipeline.py inventory --repo "$REPO" --rev HEAD --out ../new --cache ../atlas.sqlite
python compiler/pipeline.py prepare --repo "$REPO" --out ../new --scope compiler/scope.json
```

Use a separate output directory for each revision and experiment. The scope file controls the agent work. Each entry needs a distinct goal and ID, persona, icon and source path prefixes. Expand the plan to cover additional subsystems. A prefix narrows the initial packet. Readers can follow calls elsewhere in the pinned repository.

Start one fresh agent in each generated jobs/<id> directory. Give each the same instruction to read AGENT.md and task.json, follow the procedure and write result.json. No chat context or old IR is required. The directories separate inputs by convention. They are not operating system sandboxes. Use a trusted worker, a read-only target, no secrets in the workspace, and restricted tools. A job can be checked individually before assembling the full plan.

```sh
python compiler/pipeline.py check --repo "$REPO" --out ../new --job connect-app
python compiler/pipeline.py assemble --repo "$REPO" --out ../new
```

The combined compile command runs inventory, preparation, one process per missing output and final assembly. Pass the executable and arguments last. The worker should read an initial instruction on stdin, use its job directory as cwd, write result.json, and exit zero on success. For example, with a locally installed agent wrapper called my-worker, run

```sh
python compiler/pipeline.py compile --repo "$REPO" --rev HEAD --out ../run --cache ../atlas.sqlite --worker my-worker
```

The worker is supplied by the caller. This project includes no hosted agent SDK or API key. In the recorded trial the parent dispatched fresh Codex workers directly. Existing results with matching input keys are validated and reused. Different inputs require a fresh directory. Resolve a rejected result by reviewing the compiler rule, then rerunning the affected job. Preserve the original trial output for comparison.

## Outputs and limits

- inventory.json contains all tracked entries, Git blob IDs, syntax facts, imports, manifest references, literal Supervisor call fields and candidate WIT links. A declaration row holds first line, last line, node kind and lexical name. Call rows contain the line, optional enclosing declaration index and syntactic target. References can be partial or ambiguous. The code never builds or imports Psibase.
- coverage.json counts files by path group and extraction status. A group is a directory bucket. A partial parse means Tree-sitter found errors somewhere in the file. Listed files have metadata only. Submodules are pinned Git links. Symlinks are recorded without following them outside the tree.
- catalog.json groups literal CMake and Cargo declarations, UI manifests, WIT contracts, aliases and component bindings. Package records include examples and test declarations. Conditions, templates and generated code can change the effective build. A matched contract does not establish a runtime call.
- plan.json pins inputs. Each result contains components, actors, a root capability and scenarios. Assembly derives the layer grouping from the project profile, checks stable owner rules, unique identities, paths, exact source anchors, phase ordering and return stack continuity. The workflow rejects cross-job conflicts. It cannot establish semantic correctness by itself.
- compiled/provenance.json binds the revision, schema, inventory, reviewed decisions, job inputs, results and merged model. metrics.json tracks byte volume. Source returned by read.py includes line numbers and search results. Reruns can differ even at identical source revisions.

## Recorded experiment

The trial holds two independent job outputs, their reader logs and the corresponding input packets. The source-only account switch run follows both hooks with the same name to their respective plugins. The recovery run starts at an API and a test. Replay regenerates the task packets, verifies their identities and uses the recorded results at the pinned revision. Two empty reference fields from the original packet format were removed. The agent results are unchanged.

To review changes in scenario naming or step counts between fresh runs, compare the two job directories at the same Git revision.

```sh
python compiler/compare_runs.py ../first/jobs/connect-app ../second/jobs/connect-app
```

The comparison groups on entry file and anchor and flags ambiguous candidates. It never reassigns identity.

| Job | Original packet tokens | Reader tokens | Result tokens |
|---|---:|---:|---:|
| Account switch | 4,604 | 11,892 | 2,609 |
| Recovery | 4,178 | 13,277 | 2,573 |

Estimates use o200k_base. Each original packet file, reader response and result was encoded separately. These estimates exclude system context, reasoning, retries, other tools and cache pricing. They cannot be used as billed token counts.
