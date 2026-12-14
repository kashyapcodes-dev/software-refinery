#!/usr/bin/env bash
# Install the software refinery into Claude Code and Hermes. Safe to re-run.
#   scripts/install.sh          install
#   scripts/install.sh --check  verify only, change nothing
set -u
R="$(cd "$(dirname "$0")/.." && pwd -P)"
CLAUDE="$HOME/.claude"
HERMES="$HOME/.hermes"
STABLE="$HOME/.software-refinery"  # fixed path that souls/agents reference
WORKERS=(sr-pm sr-architect sr-coder sr-reviewer sr-qa sr-release)
CLAUDE_WORKERS=(verifier)
CHECK=0; [ "${1:-}" = "--check" ] && CHECK=1
fail=0
ok(){ echo "✅ $*"; }
bad(){ echo "❌ $*"; fail=1; }
step(){ echo; echo "── $*"; }

desc(){ case "$1" in
  sr-pm) echo "Product manager: idea → testable spec with Given/When/Then ACs.";;
  sr-architect) echo "Architect: boring design + small-task plan; builds the Kanban task graph.";;
  sr-coder) echo "Engineer: one planned task, test-first, own worktree/branch.";;
  sr-reviewer) echo "Reviewer: cold review; lands one squash commit on main per task.";;
  sr-qa) echo "QA: verifies every AC with evidence; failures become bug tasks.";;
  sr-release) echo "Release: closes a milestone after approval; never pushes.";;
esac; }

# link SRC DST: make DST a symlink to SRC, backing up a real file once.
link(){
  local src="$1" dst="$2"
  if [ $CHECK = 1 ]; then
    [ "$(readlink "$dst" 2>/dev/null)" = "$src" ] && [ -e "$dst" ] && ok "$dst" || bad "$dst → $src missing"
    return
  fi
  mkdir -p "$(dirname "$dst")"
  if [ -L "$dst" ]; then rm "$dst"
  elif [ -e "$dst" ]; then mv "$dst" "$dst.bak.$(date +%Y%m%d%H%M%S)"; fi
  ln -s "$src" "$dst" && ok "$dst"
}

hcfg(){ # hcfg PROFILE KEY VALUE
  local p="$1"; shift
  if [ "$p" = default ]; then hermes config set "$@"; else hermes -p "$p" config set "$@"; fi >/dev/null
}

step "Repo location"
[ "$R" = "$STABLE" ] && ok "$STABLE" || link "$R" "$STABLE"

step "Git hooks"
if [ $CHECK = 0 ]; then git -C "$R" config core.hooksPath .githooks; fi
[ "$(git -C "$R" config core.hooksPath)" = .githooks ] && ok "pre-commit hook" || bad "core.hooksPath not set"
command -v gitleaks >/dev/null && ok "gitleaks" || bad "gitleaks missing: brew install gitleaks"

step "Claude Code"
for s in "$R"/skills/*/; do s="${s%/}"; link "$s" "$CLAUDE/skills/$(basename "$s")"; done
for w in "${CLAUDE_WORKERS[@]}"; do link "$R/workers/$w/claude.md" "$CLAUDE/agents/$w.md"; done
link "$R/context/CLAUDE.md" "$CLAUDE/CLAUDE.md"

step "Hermes"
command -v hermes >/dev/null || { bad "hermes not on PATH"; exit 1; }
for p in "${WORKERS[@]}"; do
  d="$HERMES/profiles/$p"
  if [ ! -d "$d" ]; then
    if [ $CHECK = 1 ]; then bad "profile $p missing"; continue; fi
    hermes profile create "$p" --description "$(desc "$p")" >/dev/null && ok "created $p" || { bad "create $p"; continue; }
  fi
  link "$R/workers/$p/hermes-soul.md" "$d/SOUL.md"
done

if [ $CHECK = 0 ]; then
  hcfg default skills.external_dirs "[\"$R/skills\"]" && ok "default external_dirs"
  for p in "${WORKERS[@]}"; do
    hcfg "$p" skills.external_dirs "[\"$R/skills\"]" && ok "$p external_dirs"
    hcfg "$p" skills.creation_nudge_interval 0 && ok "$p skill nudge off"
  done
  hermes plugins disable agent-importers >/dev/null 2>&1 && ok "agent-importers disabled" || bad "disable agent-importers by hand"
fi

step "Check: Hermes sees refinery skills"
for p in default "${WORKERS[@]}"; do
  if [ "$p" = default ]; then out=$(hermes skills list --enabled-only 2>/dev/null)
  else out=$(hermes -p "$p" skills list --enabled-only 2>/dev/null); fi
  missing=""
  for s in "$R"/skills/*/; do n=$(basename "$s"); grep -q -w -- "$n" <<<"$out" || missing="$missing $n"; done
  [ -z "$missing" ] && ok "$p" || bad "$p missing:$missing"
done

echo
[ $fail = 0 ] && echo "All good." || { echo "Problems above."; exit 1; }
