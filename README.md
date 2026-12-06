# competitor-mapping-agent

An LLM agent that builds a competitor map for markets nobody has catalogued: handyman work, appliance repair, upholstery cleaning, the small local businesses that live on WhatsApp and a one-page site. It finds the providers, reads their sites, fills a catalogue of attributes and refuses to keep any fact it cannot point to on a page.

I built the original at Peers Consulting + Technology for a home-services client. It cut the market research from about a quarter to about a week and is built to be reused across clients: only the market and the sector layer of the catalogue change. That code and its results belong to the client, so this repository is a rebuild from scratch, with an offline demo on fictional businesses.

```mermaid
flowchart TB
    subgraph find [Find and read]
        direction LR
        C[1 config<br>market + catalogue] --> D[2 discovery<br>Claude + web search] --> V[3 list validation<br>aggregators, duplicates] --> W[4 web collection<br>home + key pages] --> E[5 extraction<br>fact + URL + quote]
    end
    subgraph keep [Keep only what checks out]
        direction LR
        R[6 public registry<br>BrasilAPI] --> K[7 checks<br>quote on the page?<br>value matches it?] --> N[8 normalisation] --> O[9 Excel<br>map, facts, review]
    end
    E --> R
    K -. held facts .-> H[human review] -. apply-review .-> O
```

## The rule: no quote, no fact

Every fact the model returns has to carry the URL of the page it came from and the exact words on that page that state it. Before a fact reaches the map, [`mapper/checks.py`](mapper/checks.py) checks three things:

1. **The quote is on the cited page.** Case and accents are ignored and a little fuzz is allowed, but a sentence the page never says fails.
2. **The value agrees with the quote.** A visit fee of R$ 60 next to the quote "visita técnica grátis" fails; so does a phone number the quote does not contain.
3. **The value has the type the catalogue expects.** Phones, amounts, CNPJs (check digits included), yes/no and lists are normalised to one format each, or flagged.

A fact that fails any check goes to a review sheet with the reason, and a person accepts or rejects it. `python -m mapper apply-review` folds those decisions back into the map. Facts from the federal company registry (through [BrasilAPI](https://brasilapi.com.br/)) need no quote; the source is the registry.

## Offline demo

```bash
python -m mapper demo
```

Four fictional repair shops in Campinas, with sites under the reserved `.example` domain in [`demo/pages`](demo/pages). The model's answers are scripted in [`demo/answers`](demo/answers), so the demo runs without an API key and gives the same result every time. Three mistakes are planted in those answers to show the checks working: a fact the site never states, a value that contradicts its quote, and a unit conversion (6 months to 180 days) a person should confirm.

```text
1. configuration        conserto de geladeira e refrigerador in Campinas: 12 attributes (8 generic, 4 sector)
2. discovery            6 candidates
3. list validation      4 kept; dropped: Classificados Campinas: conserto de geladeira: aggregator (classificados.example); Polo Norte Refrigeração Campinas: duplicate
4. web collection       8 pages from 4 sites
5. extraction           30 facts, each with a source page and a quote
6. public registry      4 facts from BrasilAPI for 1 company with a valid CNPJ
7. automatic checks     31 verified, 3 sent to review
8. normalisation        phones, amounts, CNPJs, yes/no and lists in one format each
9. output               outputs/demo_conserto_geladeira_campinas.xlsx (sheets: map, facts, review, sources)
```

What the checks held for review:

| Company | Attribute | Model said | Quote | Why it was held |
|---|---|---|---|---|
| Geladeira Fácil Assistência Técnica | `warranty_days` | 180 | "Serviço com 6 meses de garantia." | value does not match the quote |
| Frio Certo Consertos | `emergency_24h` | true | "Atendimento 24 horas, inclusive feriados" | quote not found on the cited page |
| TecFrio Campinas | `visit_fee_brl` | 60 | "Visita técnica grátis para clientes do plano anual." | value does not match the quote |

Part of the map that came out ([full workbook](outputs/demo_conserto_geladeira_campinas.xlsx)):

| Company | Phone | Visit fee | Warranty (days) | Brands | 24h | Years |
|---|---|---|---|---|---|---|
| Polo Norte Refrigeração | (19) 99876-5432 | R$ 90 | 90 | Brastemp, Consul, Electrolux, Samsung | – | 12 |
| Geladeira Fácil Assistência Técnica | (19) 3232-4545 | R$ 70 | – | – | – | – |
| Frio Certo Consertos | (19) 98111-2233 | R$ 80 | – | Brastemp, Consul, LG, Panasonic | – | – |
| TecFrio Campinas | (19) 99700-1122 | – | – | – | yes | 20 |

## Live run

```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=...
python -m mapper run configs/conserto-geladeira-campinas.yaml
```

Discovery uses Anthropic's server-side web search tool and returns the list through a `report_candidates` tool; extraction forces a `record_facts` tool call, so the output is always structured. Pages are cached in `.cache/pages`, which keeps reruns cheap and leaves a record of exactly what the model read. `ANTHROPIC_MODEL` and `ANTHROPIC_WEB_SEARCH_TOOL` override the defaults.

## A new market

Copy a config. [`configs/marido-de-aluguel-sao-paulo.yaml`](configs/marido-de-aluguel-sao-paulo.yaml) keeps the generic layer and swaps the sector layer for hourly rate, minimum charge, materials and 24-hour service.

## Tests

`pytest` covers the checks, normalisation and de-duplication, the full demo run (including the three planted mistakes and the review loop) and the requests the agent sends to Claude, with the client replaced by a fake.

## Notes

The businesses in the demo are fictional and the model's answers there are scripted, as described above. Rebuilt from scratch with Claude Code.
