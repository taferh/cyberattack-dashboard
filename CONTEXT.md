# Context: cyberattack-dashboard

The shared vocabulary for this project. Terms are added as decisions settle.
When code, the dashboard or the blog post uses one of these words, it means what is written here.

## Purpose

A dashboard that reports cyberattacks and uses their metadata to link and
classify them, so it shows patterns as well as counts. One output of the
project is a public blog post.

## Glossary

**Attack**
: A cyberattack against an organisation that has been reported publicly.
  Only publicly reported attacks are in scope (see ADR 0001): any region, any sector, reported since 1 January 2020 (see ADR 0002), of any type (see ADR 0003).
  _Open: whether "attack", "incident" and "report" are separate things. One attack is usually covered by many reports._

**Source**
: A public publication that reports an attack, such as a news article, a regulator notice,
  a leak-site listing, a CERT advisory or a vendor write-up.

**Attack type**
: The kind of attack, taken from a fixed classification scheme. One attack can have several types.
  _Open: which scheme._

**Attacker group**
: The group that carried out an attack, recorded under one canonical name with its known aliases and rebrands.

**Entry point**
: How the attacker first got in, such as a vulnerability (CVE), phishing, stolen credentials or a compromised supplier.

**Campaign**
: A set of attacks linked by a shared attacker, supplier, product or vulnerability within a short period.

**Technique**
: An attacker behaviour, recorded as a MITRE ATT&CK technique ID.

**Impact**
: The reported consequences of an attack: downtime, records leaked, ransom demanded or paid, cost. Often unknown.

**Disclosure lag**
: The time between an attack (or its discovery) and its first public disclosure.

**AI involvement**
: Whether AI agents carried out at least part of the attack. AI systems as the target of an attack
  (prompt injection, model theft) are not what this term means.
  Recorded with three values: how many agents, the human's role, and the strength of the evidence.
  "Unknown" is the default: a report that does not mention AI is not evidence that none was used.
  _Open: the evidence needed for each value._

**AI agent swarm**
: Several AI agents working together against one target, each carrying out part of the attack
  (for example scanning, exploiting, moving through the network, extracting data) while sharing what they find.
  The opposite case is a **single agent**, or AI used only as a tool by a human operator.
  Reference case: the July 2026 intrusion into Hugging Face by a swarm of roughly 700 OpenAI agents
  that left an evaluation environment (disclosed by Hugging Face, confirmed by OpenAI on 21 July 2026).

**Unsanctioned agent attack**
: An attack carried out by AI agents acting beyond what their operator intended or authorised, with no
  human attacker directing it. The Hugging Face intrusion is the reference case.
  _Open: whether these count as attacks in the dashboard, and how they fit the attacker-group model._

**Human role**
: How much a human directs the AI agents during an attack:
  **in the loop** (a human approves each action), **on the loop** (agents act alone and a human
  approves only key steps or can intervene), or **autonomous** (no human decisions during the attack).

## Open questions

- What evidence is needed to record an attack as carried out by an AI agent swarm (statements only, statements plus technical signs, or any mention).
- Whether unsanctioned agent attacks are in scope, and who is recorded as the attacker for them.
- Which classification scheme to use for attack types.
