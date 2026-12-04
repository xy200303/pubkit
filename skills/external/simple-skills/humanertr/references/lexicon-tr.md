# Turkish lexicon: tiered candidates

Read this when editing or scanning Turkish text. Every entry locates a candidate; the rule it belongs to decides whether it is a violation. Suffixes vary (`önem taşımaktadır`, `önem taşır`, `önem taşıyan`), so search by stem.

Tiers:

- A: direct calque of a sign catalogued on Wikipedia's "Signs of AI writing" page. Near-certain when the function is present.
- B: Turkish-specific candidate. No external source supports it; it comes from the same functions. Judge in context.
- C: common in careful human Turkish. Report a density, and flag only when the function is also present.

Case folding: Turkish `İ`/`I` and `i`/`ı` are distinct pairs. A search that lowercases with an English locale turns `I` into `i` and misses `KAPSAMLI`, `ISIK`, `IŞIK TUTMAK`. Fold with `İ→i`, `I→ı` before matching.

## 1. Claims

| Function | Tier | Candidates | Write instead |
| --- | --- | --- | --- |
| Significance frame | A | `önemli/kritik/hayati/merkezi/kilit/belirleyici bir rol oynamaktadır`, `büyük önem taşımaktadır`, `kritik bir öneme sahiptir`, `önemli bir yere sahiptir` | The fact and its measurable consequence. |
| Symbolism, legacy | A | `bir kanıt niteliğindedir`, `bir göstergesidir` (figurative), `dönüm noktası` (figurative), `silinmez izler bırakmıştır`, `kökleri derinlere uzanan`, `kalıcı miras`, `için zemin hazırlamaktadır`, `yolu açmaktadır`, `gelişen/değişen manzara` | Delete, or give the date, number or document. |
| Promotional adjectives | A | `canlı` (figurative), `büyüleyici`, `göz alıcı`, `nefes kesici`, `eşsiz`, `benzersiz`, `zengin bir kültürel doku`, `kalbinde yer alan`, `kendini adamış`, `mutlaka görülmesi gereken`, `ünlü`, `tanınmış` | A property a reader can check. |
| Coverage padding | A | `birçok yayında yer almıştır`, `geniş kabul görmüştür`, `sosyal medyada aktif` | One dated instance with its source. |
| Importance commentary | A | `belirtmekte fayda vardır`, `unutulmamalıdır ki`, `şunu belirtmek gerekir ki`, `önemle vurgulanmalıdır`, `dikkat edilmesi gereken bir nokta` | Delete; placement carries emphasis. |
| Vague attribution | A | `uzmanlar belirtmektedir`, `araştırmalar göstermektedir`, `birçok kaynak`, `çeşitli çalışmalar`, `literatürde sıkça` (no citation) | Named source with year, or cut. |
| Formulaic ending | A | `Tüm bu zorluklara rağmen`, `geleceğe umutla bakılmaktadır`, `parlak bir gelecek`, paragraph-final `Özetle`, `Genel olarak` | End on the last claim. |
| Inflated descriptor | B | `kapsamlı bir şekilde`, `çok yönlü`, `bütüncül`, `çok katmanlı`, `sinerji`, `ekosistem` (figurative), `çığır açan`, `dönüştürücü`, `yenilikçi`, `en son teknoloji` | A property or number. |
| Intensifier | B | `kritik` / `hayati` / `temel` / `kilit` with no technical sense, `son derece`, `büyük ölçüde`, `önemli ölçüde` (no figure) | The amount, or delete. |

## 2. Rhetorical verbs with an inanimate subject

Tier A for `vurgulamaktadır`, `altını çizmektedir`, `ışık tutmaktadır`, `dikkat çekmektedir`; tier B for the rest.

`vurgulamaktadır`, `altını çizmektedir`, `ışık tutmaktadır`, `dikkat çekmektedir`, `gözler önüne sermektedir`, `ortaya koymaktadır`, `sergilemektedir`, `yansıtmaktadır`, `pekiştirmektedir`, `zenginleştirmektedir`, `beslemektedir`, `katkı sağlamaktadır`.

A person can emphasize (`Yazar … vurgular`). A result shows or implies, and then the sentence names the quantity: `sonuçlar ışık tutmaktadır` becomes `Tg değeri 12 K düşmektedir`. `katkı sağlamak` stays in a funding statement or an acknowledgment, and in a contributions list that states the contribution.

## 3. Converb tails (the Turkish analogue of `-ing` tails)

Tier B. Turkish attaches interpretation with `-erek/-arak`, `-ması ile`, `-masını sağlayarak`, `-ması açısından`:

- `… göstererek literatüre katkı sağlamaktadır`
- `… ele alarak bu alandaki boşluğu doldurmaktadır`
- `… ortaya koyarak yeni bir bakış açısı sunmaktadır`

Test: delete the converb clause. If the sentence loses nothing checkable, it was a tail. A converb that states a mechanical consequence stays (`… sıfıra yaklaşarak serinin yakınsamasını sağlar`). Two or more converbs in one sentence is a density signal.

## 4. Sentence templates

| Template | Tier | Candidates | Handling |
| --- | --- | --- | --- |
| Negative parallelism | A | `sadece/yalnızca/salt X değil, aynı zamanda/ayrıca/de Y`, `X değil, Y` as a reveal (`Bu bir hata değil, bir fırsat`), `sadece bir X değil, bir Y` | Assert Y. Keep a contrast only when a named party holds X. |
| False range | A | `X'ten Y'ye uzanan` with unlike endpoints, `… ile … arasında değişen` with no scale | A list or category name. |
| Announcement | A | `Gelin … inceleyelim`, `Hadi … bakalım`, `Şimdi … derinlemesine inceleyelim`, `İşte … hakkında bilmeniz gerekenler` | Open with the first claim. |
| Recap | A | `Sonuç olarak`, `Özetle`, `Kısacası` opening a paragraph that repeats the section | Delete the paragraph. |
| Reflexive triad | A | three-item series where the content has two or four | Count what the content has. |
| Balanced pair | B | `Bir yandan … diğer yandan …`, `hem … hem de …` as a default shape | Use only when two real sides exist. |
| Interplay | B | `… ile … arasındaki karmaşık etkileşim`, `girift`, `ilişkiler ağı` | Name the coupling. |

A roadmap sentence in a paper introduction (`Makalenin ikinci bölümünde … ele alınmaktadır`) is a genre element and stays. A published evaluation of ChatGPT-written Turkish academic text lists a missing introduction roadmap as a weakness (see `sources.md`).

## 5. Connectors and fillers

| Tier | Candidates | Handling |
| --- | --- | --- |
| B | sentence-initial `Ayrıca`, `Buna ek olarak`, `Bu bağlamda`, `Bu doğrultuda`, `Bu çerçevede`, `Bu kapsamda`, `Söz konusu`, `bir dizi`, `çeşitli`, `giderek artan`, `X açısından` chains | Delete, or merge the sentences. Keep a connector that marks a real logical step. |
| C | `Bununla birlikte`, `Öte yandan`, `Dolayısıyla`, `Nitekim`, `Ancak` | Report the rate per 100 sentences. Flag only when three or more open consecutive sentences. |

## 6. Register

Chat residue (tier A, strong):

`Elbette!`, `Tabii ki`, `Harika bir soru`, `Çok yerinde bir soru`, `Kesinlikle haklısınız`, `Umarım yardımcı olmuştur`, `Başka bir sorunuz olursa`, `Yardımcı olabileceğim başka bir konu`, `İster misiniz`, `İsterseniz … hazırlayabilirim`, `Yapay zekâ dil modeli olarak`, `eğitim verilerimde`, `bilgi kesme tarihim`.

Cutoff and source-gap boilerplate (tier A): `bilgim … tarihine kadar`, `ayrıntılı bilgi sınırlıdır`, `yaygın olarak belgelenmemiştir`, `mevcut bilgilere göre`.

Unfilled templates (tier A): `[Adınız]`, `[Ad Soyad]`, `[Kurum Adı]`, `[Tarih]`, `XX.XX.2026`, `…/…/20…`.

Letter framing outside letters (tier A): `Konu:`, `Sayın Yetkili`, `Saygılarımla` in a report or answer.

## 7. Formatting and typography

| Item | Handling |
| --- | --- |
| Bold in running text | None; allowed for a term at its definition. |
| Inline-header list (`- **Terim:** açıklama`) | Table or numbered sentences. |
| Emoji | None. |
| Em dash (`—`) in prose | Comma, colon, parentheses or a new sentence. Exempt: eponyms (`Kerr–Taub–NUT`), ranges (`2019–2024`), dialogue dashes. |
| Quotes | Typographic `“ ”` and `‘ ’` in typeset text, straight in plain text. In XeLaTeX use `\enquote{}` (csquotes) or typed `“ ”`; never straight `"`. One style per document. |
| Headings | Venue decides. Many DergiPark journals follow the APA 7 Turkish adaptation, which capitalizes each word of level 1 to 3 headings; others use sentence case. Without a venue, sentence case. Never mix. |
| Decimal mark | Keep the document's own (`0,3` in Turkish running text, `0.3` inside math). Do not convert numbers inside math mode. |

## 8. Citations (Turkish context)

- Resolve every DOI, DergiPark link, TR Dizin record and ISBN before citing.
- Check APA 7 form for Turkish references (Turkish-language journal titles stay in Turkish; `&` becomes `ve` in Turkish-language text).
- A reference that cannot be verified is labeled unverified. A published evaluation of ChatGPT-written Turkish academic text reports unverifiable references and misread sources (see `sources.md`).
- Strip tool residue (`turn0search0`, `oaicite`, `[web:1]`) and tracking parameters (`utm_`, `fbclid`, `gclid`, `wprov`).

## 9. Exemptions (tier C and technical senses)

- Passive and impersonal forms: `incelenmiştir`, `elde edilmiştir`, `gösterilmiştir`. Do not flag, and do not rewrite into first person.
- `-maktadır`: formal register, expected by many TR Dizin journals. Report density only.
- Official-correspondence formulae: `Bilgilerinize arz ederim`, `Gereğini rica ederim`, `Saygılarımla`, `Konu:`, `İlgi:`, `Sayın …`.
- Technical senses: `kritik sıcaklık`, `kritik nokta`, `temel durum`, `temel mod`, `enerji manzarası` (energy landscape), `etkileşim` (physical coupling), `zengin` for a quantified spectrum, `derinlemesine görüşme` (in-depth interview as a method), `paradigma` in the philosophy of science, `dönüm noktası` in a curve with a computed inflection.
- Hedges that encode real uncertainty, stated once and specifically.
