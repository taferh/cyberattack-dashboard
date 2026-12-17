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

## Open questions

- Which questions the dashboard and the blog post must answer, since they decide which metadata to collect.
- Which classification scheme to use for attack types.
