---
slug: sample
status: draft
---
# Design: URL shortener

## Approach (one paragraph)
One CLI that stores short codes in a JSON file.

## Design A
Constraint: smallest interface
One function, `shorten(url)`; storage and collisions are hidden inside.

## Design B
Constraint: most general-purpose
A store interface with `put`, `get` and pluggable code generators.

## Comparison
| criterion | A | B |
|---|---|---|
| interface size | 1 function | 3 methods |
| what each hides | storage, codes | storage only |
| complexity pushed to callers | none | choosing a generator |
| layering | one layer | two layers |
| error cases | bad URL | bad URL, missing generator |
| cost/risk | low | medium |

## Synthesis
### Taken from A
The single entry point.

### Taken from B
`get` for lookups.

### Rejected (and why)
Pluggable generators: no AC needs them.
