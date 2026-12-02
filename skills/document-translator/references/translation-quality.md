# Translation quality checklist

## Always
- Translate meaning, not words; restructure sentences to sound native.
- Keep one term per concept for the whole document (check `context_before`; when unsure, search
  the work file for how you translated a term earlier).
- Keep the source's register and audience. Notes from the user override this.
- Leave unchanged: code, identifiers, file names, URLs, product/brand names, people's names,
  units and numbers (but adapt *number formatting* only if the user asks for localisation).
- Don't translate acronyms blindly: keep established ones (AI → IA in es/fr/it/pt; HTML stays HTML).
- Academic text: keep citation markers (`[12]`, `(Smith, 2020)`, superscripts) exactly; keep
  equation variables; keep figure/table numbering ("Fig. 3" → "Fig. 3"/"Abb. 3"/"图3").
- UI strings and slides: be concise; target text often grows 15–35 % (German, French, Spanish).

## Formality (T–V distinction)
Pick one and stay consistent unless the notes say otherwise:
- German *Sie* (business/docs) vs *du* (marketing, developer docs that already use it).
- French *vous* by default; Spanish *usted* for formal/legal, *tú* for most product/marketing (es-ES and es-419 differ: *vosotros* only for Spain).
- Portuguese: pt-BR *você*; pt-PT avoid *você* in formal text (use third person / *o senhor*).
- Japanese: です/ます for documents; Korean: 합니다체 for formal documents, 해요체 for friendlier text.

## Punctuation & typography
- French: non-breaking space before `: ; ! ?` and inside « guillemets ».
- German: „Anführungszeichen“; Spanish/Italian/Russian « » or “ ” per house style; Spanish opening ¿ ¡.
- Chinese/Japanese: full-width punctuation （，。：「」), no spaces between words.
- Don't convert straight quotes inside code or tokens.

## Right-to-left (ar, he, fa, ur)
- Write naturally; the rebuild step sets RTL direction. Keep Latin-script terms, numbers and
  tokens as they are; bidi handling places them correctly.

## CJK
- No word spaces in Chinese/Japanese; Korean uses spaces. Length ratios differ (check.py skips them).

## Dates, numbers, currency (only when localising)
- en-US 03/04/2025 = March 4; most of Europe = 3 April. Prefer unambiguous forms ("4 March 2025").
- Decimal separators: 1,234.5 (en) / 1.234,5 (de, es, it, pt) / 1 234,5 (fr, ru).
