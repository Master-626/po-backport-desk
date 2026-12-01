# Why a backport review rather than another translation platform?

The [PKP discussion on LTS and development translations](https://github.com/pkp/pkp-lib/discussions/8038) documents the practical conflict: volunteers should not translate the same strings repeatedly, yet branch differences and moved keys make cherry-picks unreliable. Its 2022 description of Weblate is historical, **not** a claim about the current product. [Current Weblate documentation](https://docs.weblate.org/en/latest/admin/projects.html) describes additional branch components.

A mature alternative is [Pology's summit workflow](https://pology.nedohodnik.net/doc/user/en_US/ch-summit.html). [PKP's published summit tooling](https://github.com/asmecher/summit-tools) gathers branch content, centralizes translation and scatters it back. Choose that approach if you want to reorganize ongoing translation work around a shared source of truth. Nothing from those projects is bundled or executed here.

This desk instead answers one release question: which incoming translations may a maintainer take into **this particular unchanged LTS snapshot**? It owns neither branch, does not translate text, performs no Git writes and has no translation-memory lookup. If all you need is a fresh language catalog from one template, gettext tools alone are usually simpler.
