# Quayside: one reviewed handoff

[Play the browser recording](https://master-626.github.io/po-backport-desk/watch.html) · [Download MP4](walkthrough.mp4) · [English captions](walkthrough.vtt) · [Reproduce the tour](../../scripts/browser.md)

| View | Evidence |
| --- | --- |
| [Branch proof](desk.png) | The synthetic French workspace has eleven entries to inspect. |
| [Conflict and exact key](conflict.png) | Both branches changed `Dispatch now`. Keep the target's “Valider le départ” rather than replacing it with “Envoyer maintenant”. |
| [Safe transfer](candidate.png) | The target still matches the base for `Print receipt`. Accept the upstream “Imprimer le justificatif”. |
| [Blocked wording](blocked.png) | The upstream `Pier number` translation is fuzzy. Its text is visible, but its take control is disabled. |
| [Named handoff](handoff.png) | After reloading, the desk exports one applied translation and its fingerprinted receipt. |

Chrome 158.0.8127.38; 1,440 × 900, eight captioned chapters. The scripted session generated no off-origin HTTP requests or unhandled page exceptions. Both actual browser downloads were checked: the PO digest in the downloaded receipt matched the downloaded PO (`d198490417c5d490fdf66e6db7aaab0a0c36544a91b873b4d79a35a8d9dd5093`). All input text in this demonstration comes from the repository's original fixture.
