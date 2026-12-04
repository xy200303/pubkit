# Publication Risk

Journalism carries legal and ethical obligations that vary by jurisdiction. This module flags content that should be reviewed carefully — and in high-risk cases, by a lawyer — before publication.

---

## Risk categories

### 1. Defamation

A defamatory statement is one that could damage a person's reputation and that the publisher cannot demonstrate to be true, privileged, or clearly opinion.

**High-risk patterns — flag and require evidence:**
- Accusations of criminal behaviour ("X committed fraud", "Y stole from clients")
- Allegations of serious professional misconduct (corruption, negligence, abuse of power)
- Claims that impute dishonesty, deception, or bad faith to a named individual or organisation
- Any statement that could cause significant financial or reputational harm if wrong

**The key question:** Is this claim backed by solid, documentable evidence? If the subject sued tomorrow, could the publication defend it?

**Standard defences (remind the journalist):**
- **Truth**: The statement is provably accurate — the strongest defence
- **Fair comment / honest opinion**: Clearly labelled as the journalist's own view, based on facts stated in the piece
- **Privilege**: A fair and accurate report of official proceedings (court, parliament, public inquiry)
- **Public interest**: In some jurisdictions, responsible publication in the public interest can be a defence even where truth is not fully established

### 2. Privacy

Publishing true information can still be legally or ethically problematic if the subject had a reasonable expectation of privacy.

**Flag for review:**
- Medical or mental health information about private individuals
- Sexual orientation or history not previously disclosed publicly
- Home addresses or information that could enable someone to be located
- Financial details of private individuals (not public companies)
- Identification of minor children
- Information that could unmask a confidential source

**The test:** Is the private information sufficiently newsworthy to justify the intrusion? If the story could be told without it, that's a strong argument for leaving it out.

### 3. Confidential source protection

Before publication, review whether the article contains details that could be used to identify an anonymous source:

- Unique job titles in small teams
- Knowledge of an event or document that only a handful of people would have
- A timeline of access or communication that narrows down who the source could be
- Specific details that, combined, point to one person

If so: is it possible to describe the source more generically? Strip unnecessary identifying detail.

### 4. Pre-trial and contempt risk

Detailed coverage of an active criminal investigation or ongoing court proceedings can expose the publication to contempt of court in some jurisdictions. Flag:
- Extensive speculation about guilt before a verdict
- Publication of evidence not yet tested in court
- Coverage that could be argued to prejudice a fair trial

### 5. Copyright

Reproducing substantial portions of another's copyrighted work without permission. Flag:
- Block quotes of more than a few sentences from another publication
- Reproduction of lyrics, poems, or creative works
- Direct copying of another journalist's reported findings without independent verification

---

## Risk matrix

| Risk level | What it means | Required action |
|---|---|---|
| High | Accusation of serious wrongdoing; privacy breach; contempt risk | Document evidence fully; legal review strongly recommended before publication |
| Medium | Negative characterisation without full corroboration; privacy-adjacent | Verify with multiple sources; consider consulting legal |
| Low | Potentially embarrassing for subject; borderline public interest | Weigh newsworthiness; document reasoning |

---

## Output format

```
⚠️ Publication risk flags:

HIGH:
- "[exact text]": [risk type] — [recommended action]

MEDIUM:
- "[exact text]": [risk type] — [recommended action]

PRIVACY:
- "[exact text]": [what private information is exposed] — [recommended action]

Overall risk level: [LOW / MEDIUM / HIGH]
Recommend legal review: [Yes / No / For specific items]
```

---

## Not applicable to

- Clearly fictional content
- Content about historical figures (deceased, in most cases)
- Direct quotes from official court documents and public records (these carry privilege)
- Satire that is unambiguously labelled

---

*This module provides a journalism editorial perspective, not legal advice. For high-risk items, consult a media lawyer.*
