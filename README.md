# Psibase Atlas

An offline explorer and a Git-aware review tool. The seed has 132 capabilities across 11 domains and 33 scenarios. The seed comes from gofractally/psibase at 5beda8b2565e129a6eb67e19f6edcac2f13c0104. The compiler checks the Git tree and embeds only referenced paths and example changes. The browser reads compact JSON directly from the HTML file.

## Compiler trial

See [compiler/README.md](compiler/README.md) for the Git inventory, fresh agent workflow, measured token estimates and reproducible two-job model. The trial is independent of the curated map. To regenerate its page, run the replay command in that guide and copy compiled/index.html to dist/compiled.html.

## Discover a hierarchy

For an independent first pass give a fresh agent only GROUPING.md and the target checkout at a fixed revision. Ask it to derive both hierarchies and return the evidence and disputed placements before opening an existing model. Save this first pass for comparison. Then give it REVIEW.md, the schema and the model for reconciliation. For a maintenance pass start with the review packet. The instructions are included in Download source. Open grouping.html to read or download the generic instructions separately.

## Compile and evaluate a historical slice

The two files in history/ are independent agent outputs from Git with no prior IR or conversation. Adjacent Markdown files record assumptions. The main map is a separately curated seed. The first runs predate the facts packet and the second-pass guidance in COMPILE.md. To repeat, give a new agent COMPILE.md, GROUPING.md, schema.json, Git access and the scope below. Save its unedited history.json and notes in a scratch directory. In a disposable copy, place the JSON under history/<pr>.json and run the checks below. Evaluate against the evidence and regression tests before promoting the result.

Both trials use persona app-user (App user), root account-access (Account access), icon sessions. PR 2159 at d89cbf4 covers account recovery, partner setup and changing a key. PR 2455 at 5d2e767 covers sign-in on cache miss, initiating a connection after token expiry, logout, app disconnection and browser removal. Each comparison uses the merge's first parent.

The compiler resolves ownership by path and reconciles explicitly reviewed scenario aliases from decisions.json. It rejects duplicate owners and conflicting path claims. Local IDs can differ between runs. Semantic matches still need review. Only add an alias after verifying goal, actor and initial conditions. Run test_decisions.py to check the original regressions. These expectations live outside the agent's inputs.

```sh
python facts.py --repo ../psibase --rev 5d2e767 --cache /tmp/atlas-facts.sqlite > facts.json
python test_decisions.py
```

Use facts.json for triage alongside affected.json. The first lists changed declaration ranges and lexical call sites by Git revision. The second locates existing model dependencies. The optional SQLite cache reuses parsed blobs keyed by language, extractor version and content. WIT uses line matching. Neither packet establishes reachability. Read source to confirm each boundary. This workflow prepares inputs for an agent and validates its output. It does not invoke a model provider.

## Reproduce

Run from the extracted atlas directory with Python 3.11+, Git and a Psibase checkout. The example keeps the two projects as siblings.

```sh
git clone https://github.com/gofractally/psibase.git ../psibase
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python atlas.py validate --repo ../psibase --rev 5beda8b2565e129a6eb67e19f6edcac2f13c0104
python atlas.py build --repo ../psibase --rev 5beda8b2565e129a6eb67e19f6edcac2f13c0104
xdg-open dist/index.html
```

Open dist/index.html directly in a browser. The source archive in the header includes the model and generator. Omit --rev to analyze HEAD. Uncommitted Psibase files are excluded. The two historical examples require their merge commits and first parents locally.

## Compare a pull request

Change impact opens the most recent available example. Each history file contains two reviewed model slices, the merge SHA, its first parent and a short account of the behavior. Both snapshots use the same renderer. Before and After choose a revision. Show changes independently controls highlighting. The comparison is limited to the represented scenarios. The current model and its broader path matches are separate.

Raw model diff is a unified diff of review-scope.json. The two JSON downloads use one record per line in traversal order. A scenario record starts a new trace and a phase record starts a new section of that trace. Positions, UI labels and source line numbers are resolved when building the viewer. To verify the diff, save the Before JSON as review-scope.json and run git apply on the downloaded .diff in a temporary directory. Compare the result byte for byte with the After JSON. The Atlas revisions screen compares separate versions of the full model using model_patch.py.

To add another example, supply a reviewed history file. The compiler checks the commit pair, source anchors, stack continuity and scenario references before deriving the unified diff. It skips examples absent from shallow clones. Path matching alone cannot reconstruct historical behavior.

## Try a change

```sh
python atlas.py affected --repo ../psibase --base d89cbf4^ --rev d89cbf4
python atlas.py affected --repo ../psibase --file packages/system/AuthRecover/service/src/lib.rs
python atlas.py show --repo ../psibase --id temporary
python atlas.py show --repo ../psibase --id auth
```

The report applies the current model to both old and new paths, including deleted files. A direct match selects every scenario that uses the component as sender, receiver or evidence. This overselects within a file and misses indirect changes. No match means discovery work remains. Historical PRs demonstrate retrieval, not predictive accuracy.

## Review and apply a model diff

Start with the affected report to locate likely edits. Inspect the actual code change and edit a candidate copy of the model. A refactor can leave behavior unchanged. A newly added feature may have no previous source reference. An empty patch is valid.

The included comparison is a reorganization of the capability hierarchy, architecture and scenario phases at one Psibase revision. It compares the previous Atlas model to this one. Open Change impact and select Atlas revisions. Added and edited entities appear in the target views. Removed entries and replaced steps remain in the summary. The hosted viewer is read-only.

Run these commands from a current Atlas checkout containing the candidate model. Use a separate directory for the previous model and a new directory for the applied tree.

```sh
python model_patch.py diff ../previous/model model --preview comparison.json > change.json
python atlas.py build --repo ../psibase
python model_patch.py apply ../previous/model change.json ../applied-model --repo ../psibase
python model_patch.py diff ../applied-model model
```

The last command should report no changes. Commit the reviewed target model and regenerate the index and source baseline against the reviewed code revision. Applying the patch only writes the new directory. It leaves the base model, baseline, source checkout and hosted site untouched.

Change records bind stable entity IDs to before and after values. A missing value on one side denotes addition or removal. Containment uses ordered IDs. Interactions are ordered within each scenario and compared by content. The patch includes SHA-256 hashes of both normalized models. Apply checks the base, each old value, target digest, target schema, graph and source anchors. The digest checks identity, not authorization. A stale source baseline is reported separately. Schema migrations must be supplied alongside the target tooling. The smaller comparison.json file only drives the preview and is ignored if the target model changes.

## Model vocabulary

A persona identifies a user role. A capability describes an outcome available to that role. The capability tree answers what the user can accomplish. A scenario describes one path under specific conditions. A phase groups consecutive interactions within that scenario. An interaction records a directed exchange or an internal state change. A step number gives its one-based position. The overview and playback controls are projections.

Model patches use atlas-2. Regenerate earlier patches after migrating both models. Rename capability workflows to scenarioIds, domain flows to scenarios, and scenario steps to interactions. Supply model/layers.json. Keep external automation keys such as GitHub Actions workflow_dispatch unchanged.

## Reviewed decisions and access

The agent curates the IR. The compiler validates it against the checkout and decisions.json. This reviewed file stays outside the generated model directory. A candidate patch cannot overwrite it. Each ownership rule identifies a primary component, optional exceptions for distinct resources and the reason. A trailing slash covers the whole source directory. The reverse index includes the owning component for a newly added file under that prefix. Deliberately revise a rule when the boundary actually changes. Run python test_decisions.py to check the contract.

A scenario ID identifies the same situation across revisions. Keep its name stable as behavior changes. Give the before and after descriptions the differences. A genuine editorial rename requires a scenarioRenames object on the history record, keyed by stable scenario ID with a short rationale. Update any corresponding title decision separately. The renderer compares by ID even with change highlighting disabled.

Each scenario requires entry.kind (interface, api or test) and entry.access keyed by persona ID. Verified means a source-backed route for that persona was identified in the snapshot. It does not guarantee deployment or authorization for a particular user. Use notFound with an entry.note when an investigation found no route, or unknown when access has not been reviewed. An API or a test alone cannot justify verified. The map summarizes the status of traced scenarios for the selected persona. A capability without any modeled scenarios has no access assessment. New access evidence warrants a deliberate revision to accessReview and a trace of the real interface. Never invent a screen to complete a path.

## Maintain

The JSON Schema validates a combined object with layers, architecture, components, actors, personas and domains. A domain file has a root and a separate list of scenarios. Every capability uses the same recursive definition. Its children hold more capabilities, and its scenarioIds list holds zero or more local scenario IDs. Parent scope includes every scenario in its subtree. The map only walks the capability hierarchy. IDs are globally unique. Add a domain as model/<root-id>.json and list it in model/personas.json. Each persona selects an ordered list of root IDs. Roots can be shared. Each nested child has one structural parent. Optional uses IDs connect related capabilities across the hierarchy without duplicating their scenarios. The validator checks reachability and cycles. Optional sources on capabilities identify supporting code or guides where a scenario is not mapped.

Architecture opens a layered diagram. When several scenarios exist, choose one or use Overview to see them together. Select a breadcrumb to return to its branch on the capability map. Choose Full scenario or a phase to highlight its paths on the same diagram. Play and the slider stay within the selection. Left and Right move one step. Space replays the current step. Ctrl+Left and Ctrl+Right jump to the first step of the previous or next phase. In single-phase mode the phase selection follows the jump. Playback and shortcuts stop at the boundaries. Reset returns to the start of the selection. Select a wire to jump to its next occurrence, the step counter in the controls to inspect evidence, or reset to see all selected paths. The active arrow and the sequence diagram share one label with the action and any distinct payload. The counter opens source evidence for a modeled interaction. Step numbers refer to source interactions. The slider counts playback positions, including extra returns.

The ordered rows in model/layers.json supply titles, colors and the mapping from participant kinds to layers. Declare each kind in exactly one row. Empty layers are hidden. The renderer places and routes the visible participants. Component source files are evidence. An interaction can use sourcePath to resolve an anchor in another file belonging to its source component. Both files participate in reverse lookup.

In model/architecture.json, system is the root of the optional grouping hierarchy retained for model comparison. Every component, actor and subgroup must occur exactly once. Layers places endpoints by kind independently of that tree. Optional scenario phases are named sections with one-based start positions in the existing steps. They must begin at 1 and increase strictly. Without them the whole scenario forms a single phase.

The diagram partitions the selected endpoints by kind and links them using logical interactions. Identity and placement come from the model and a shared layer order. External actors and gateways are defined in actors.json. Interface scenarios begin with a supported actor interaction. An API or test trace begins at the earliest supported boundary. Label assumptions with context. The recovery examples have plugin or service-test evidence only. No end-user interface was located at the reviewed revisions. Select View sequence to generate the selected scenario on demand. Dashed arrows show modeled replies. Dotted arrows show inferred transfers of control. Order and payloads are curated from source.

Replay builds a call stack. When the next sender is an earlier caller, the dot retraces existing edges to that caller. At the end it returns to the initiating interface, runtime or test harness unless the last interaction is a handoff. A handoff ends the scenario at its receiver. At most one immediate reply can share a playback position with its call, and only within one phase. Each subsequent return has its own position. The full trace is resolved before selecting a phase. Inferred returns carry no payload and do not enter the impact index. An unrelated sender fails validation. The model currently describes one causal path per scenario and does not simulate concurrent execution.

The capability map opens only the selected branch and its ancestors on a deep link. Leaf labels are inert. A separate layers button opens a modeled architecture. The scope for the tabs follows the last expanded branch. The service call path and transaction envelope are condensed. The recovery partner path uses a service test.

The builder uses Tree-sitter to resolve the enclosing Rust, C++ or TypeScript declaration for each unique source anchor when possible. CLI affected --base compares changed lines on both revisions with declaration ranges and reports priority steps alongside broad file candidates. Renames, macros, dynamic dispatch and unmodeled callers can require manual review. The browser supports pasted paths for broad matching. The bundled PRs include hunk-level matches against the current model. Select Change impact and open any view to keep the comparison active across tabs. The map can hide unmatched branches. The replay begins on a highest-ranked step in the selected scope. Diamond markers indicate declaration overlaps, circles indicate file or dependency candidates. These are review hints, not proof of changed behavior. Paths are local to the browser session. No declarations are hand-copied into the model.

The index is rebuilt from the model on every invocation. Validation checks IDs, references, tracked paths, unique anchor lines and Git blob hashes. A moved line resolves automatically. A missing or ambiguous anchor stops the build. Changed bound files produce a warning in the build and fail validation until reviewed. No machine check establishes that an interpretation is correct.

To trial CI in a fork, put this directory at atlas/ in the Psibase root. Copy review.yml to .github/workflows/atlas.yml. The read-only workflow creates an agent review packet before validation. Supply the packet, including REVIEW.md and GROUPING.md, to a coding agent with a checkout. No vendor credentials or automatic commits are configured. Review proposed changes before accepting all bound file hashes together.

```sh
python atlas/atlas.py build
# Only after reviewing every changed dependency
python atlas/atlas.py baseline
python atlas/atlas.py validate
python atlas/atlas.py build
```

Commit the reviewed model and baseline together. Rebuild the static file at the target revision to refresh a hosted copy. Do not distribute builds from private checkouts without reviewing the embedded paths, source lines and model.
