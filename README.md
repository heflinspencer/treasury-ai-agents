# Treasury AI Agents

Small, public projects applying LLM tools and agents to bank treasury and asset-liability management work. Built while working through the Anthropic Academy courses.

All data is public or synthetic.

| Folder | What it is | Status |
|---|---|---|
| `00-first-call` | Structured extraction of central bank rate decisions with the Claude API, with a small evaluation | Done |
| `01-rates-research-agent` | An agent that pulls public rates data through tools and drafts a weekly brief with every figure traced to source | Done: agent, 409 offline tests, and an evaluation of 41 graded live runs with failures stated |
| `02-alm-mcp-server` | An MCP server exposing ALM model functions so Claude can run and explain a rate scenario | Not started |
| `03-model-doc-reviewer` | A skill that checks a model documentation pack against a model-risk checklist | Not started |

Each folder that has been started has its own README with how to run it, results and limitations.

## Setup

Tested with Python 3.14.

```bash
git clone https://github.com/heflinspencer/treasury-ai-agents.git
cd treasury-ai-agents
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Add your Claude API key to `.env`. The tests in `01-rates-research-agent` do not need a key.
