# Sources and provenance

Read this file when someone asks why a rule exists, how reliable the signs are, or where the numbers come from.

## The page

Wikipedia:Signs of AI writing is an advice page from WikiProject AI Cleanup, written as a field guide for detecting undisclosed LLM text on Wikipedia. It has no policy or guideline status. What it says about its own reach:

- Each sign is evidence of possible AI authorship, and none is proof. Models learn from human text, Wikipedia included, and many of the habits occur in human genres such as opinion writing and fan fiction.
- The list bans no word or punctuation mark. The page states that nobody claims only AI uses em dashes.
- A sign points to an underlying problem such as unsupported claims or fabricated sources. Removing the sign while keeping the problem only makes detection harder, the page says.
- The proposed mechanism is regression to the most probable phrasing, which replaces specific facts with statements that would fit many topics.
- Each model has its own idiolect, so a list tuned to one model or year misses others.
- Detectors such as GPTZero should not be relied on alone. The page cites a 2025 preprint in which frequent LLM users judged authorship correctly about 90% of the time. Russell et al. (ACL 2025) report that five such readers, voting together, misclassified 1 of 300 articles; the page's reference list could not be viewed to confirm it is the cited study.
- Some signs are specific to wikitext (Markdown inside wikitext, broken citation templates). This skill generalizes them: markup must suit the target medium, and tool residue never reaches the output.

## How this skill was built

The rules were derived on 29 October 2026. Wikipedia could not be fetched directly from that workspace, so they rest on search extracts of the then-current revision, checked against an earlier snapshot of the page's categories (the humanizer skill, v2.5.1). Four categories were not confirmed in current extracts and come from that snapshot or from prior knowledge of the page: copula avoidance, synonym cycling, false ranges and letter framing.

The physics exemptions, the Turkish candidates and the scanner are additions. The Turkish list is an extrapolation and carries no support from the page.

## Evidence on the markers

- Pew Research Center measured the markers in a sample of web pages between January 2023 and July 2025. AI-typical vocabulary rose from 11.9 to 28.2 uses per 10,000 words, em dashes from 5.8 to 8.6, negative parallelism from 0.9 to 2.7 and the serial comma from 34 to 51. A marker that common in web text loses value as evidence of authorship.
- Kobak et al. (Sci. Adv. 2025) estimate from excess style vocabulary that at least 13.5% of 2024 PubMed abstracts were processed with LLMs. A 2026 follow-up by the same group puts PubMed Central full texts with excess LLM vocabulary at 89% by the end of 2025.
- Frequent LLM users identify AI text from its vocabulary and from subtler cues such as formality (Russell et al., ACL 2025). The markers therefore matter for manuscripts and referee responses as well as for chat.

## BibTeX

```bibtex
@misc{wp_signs_ai_writing,
  author       = {{WikiProject AI Cleanup}},
  title        = {Wikipedia:Signs of AI writing},
  howpublished = {\url{https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing}},
  note         = {Advice page; read through search extracts on 2026-10-29}
}

@inproceedings{russell2025people,
  author    = {Russell, Jenna and Karpinska, Marzena and Iyyer, Mohit},
  title     = {People who frequently use {ChatGPT} for writing tasks are accurate and robust detectors of {AI}-generated text},
  booktitle = {Proceedings of the 63rd Annual Meeting of the Association for Computational Linguistics (Volume 1: Long Papers)},
  pages     = {5342--5373},
  address   = {Vienna, Austria},
  publisher = {Association for Computational Linguistics},
  year      = {2025},
  doi       = {10.18653/v1/2025.acl-long.267},
  url       = {https://aclanthology.org/2025.acl-long.267}
}

@article{kobak2025delving,
  author        = {Kobak, Dmitry and Gonz{\'a}lez-M{\'a}rquez, Rita and Horv{\'a}t, Em{\H{o}}ke-{\'A}gnes and Lause, Jan},
  title         = {Delving into {LLM}-assisted writing in biomedical publications through excess vocabulary},
  journal       = {Science Advances},
  volume        = {11},
  number        = {27},
  pages         = {eadt3813},
  year          = {2025},
  eprint        = {2406.07016},
  archivePrefix = {arXiv}
}

@misc{holzwarth2026most,
  author        = {Holzwarth, Lena and Gonz{\'a}lez-M{\'a}rquez, Rita and Kobak, Dmitry},
  title         = {Most biomedical publications show signs of {LLM}-assisted writing},
  year          = {2026},
  eprint        = {2608.10715},
  archivePrefix = {arXiv}
}

@misc{pew2026internet,
  author       = {{Pew Research Center}},
  title        = {How much of the internet is written with {AI}?},
  year         = {2026},
  month        = aug,
  howpublished = {\url{https://www.pewresearch.org/data-labs/2026/08/20/how-much-of-the-internet-is-written-with-ai/}}
}
```
