// Pages of the captions: what stays together and when a page starts.
// Compound numbers stay on one page: "1 миллиард 400 миллионов", "25 000", "двести пятьдесят тысяч", "5 %".
// So does a name in Latin letters: "Liquid Death", "Coca Cola Zero".
import type {Caption} from '@remotion/captions';

const NBSP = '\u00a0';
const DIGITS = /^[«"“(~≈<>+−–-]*[$€₽£№]?\d[\d.,:/]*[%$€₽£]?$/;
const SCALE = /^(тысяч[аиуе]?|тысяч(ам|ами|ах|ей|ью)|тыс|миллион(а|у|ом|е|ы|ов|ам|ами|ах)?|млн|миллиард(а|у|ом|е|ы|ов|ам|ами|ах)?|млрд|триллион(а|у|ом|е|ы|ов|ам|ами|ах)?|трлн)$/;
const UNIT = /^(%|₽|\$|€|£|процент(а|у|ом|е|ы|ов|ам|ами|ах)?|руб|рубл(ь|я|ю|ём|ем|е|и|ей|ям|ями|ях)|доллар(а|у|ом|е|ы|ов|ам|ами|ах)?|евро)$/;
const ONES = 'один|одна|одно|одного|одной|одному|одну|одним|одном|два|две|двух|двум|двумя|три|тр[её]х|тр[её]м|тремя|четыре|четыр[её]х|четыр[её]м|четырьмя|(пят|шест|сем|девят|десят)(ь|и|ью)|восемь|восьми|восемью|восьмью|полтора|полторы|полутора';
const TEENS = '(один|две|три|четыр|пят|шест|сем|восем|девят)надцат(ь|и|ью)';
const TENS = '(два|три)дцат(ь|и|ью)|сорок|сорока|(пять|шесть|семь|восемь)десят|(пяти|шести|семи|восьми)десяти|девяност[оа]';
const HUNDREDS = 'ст[оа]|двести|двухсот|триста|тр[её]хсот|четыреста|четыр[её]хсот|(пять|шесть|семь|восемь|девять)сот|(пяти|шести|семи|восьми|девяти)сот';
const WORDS = new RegExp(`^(${ONES}|${TEENS}|${TENS}|${HUNDREDS})$`);

const bare = (text: string) => text.trim().toLowerCase().replace(/^[«"“(]+|[.,!?…:;»”")]+$/g, '');
const isNumber = (w: string) => DIGITS.test(w) || WORDS.test(w);
const isScale = (w: string) => SCALE.test(w);
// "в 2020, 400 компаний": punctuation ends the number; an abbreviation ("400 млн.") does not.
const SHORT = /^(тыс|млн|млрд|трлн|руб)\.$/i;
const ends = (text: string) => /[.,!?…:;»”")]$/.test(text.trim()) && !SHORT.test(text.trim());

/** End of a sentence: a new caption page after it. */
export const endsSentence = (text: string) => /[.!?…]["»”)]*$/.test(text.trim()) && !SHORT.test(text.trim());

/** Do two neighbouring words belong to one number? */
export const sameNumber = (prev: string, next: string): boolean => {
  if (ends(prev)) return false;
  const a = bare(prev);
  const b = bare(next);
  if (!isNumber(a) && !isScale(a)) return false;
  return isNumber(b) || isScale(b) || /^[%₽$€£]$/.test(b) || (isNumber(a) && UNIT.test(b));
};

const LATIN = /^[a-z][a-z0-9'’&.+-]*$/;
const NAME_MAX = 20; // characters: a longer foreign phrase is broken as usual

/** Do two neighbouring words belong to one name in Latin letters? */
const sameName = (prev: string, next: string): boolean => !ends(prev) && LATIN.test(bare(prev)) && LATIN.test(bare(next));

/**
 * createTikTokStyleCaptions starts a new page only at a token with a leading space, so the words that continue a number
 * or a name get a non-breaking one. On the page it also keeps "400 миллионов" on one line; after "миллиард" the line may break
 * (lineText).
 */
export const glueWords = (captions: Caption[]): Caption[] => {
  let name = 0; // length of the name so far
  return captions.map((cap, i) => {
    const prev = i > 0 && cap.text.startsWith(' ') ? captions[i - 1].text : '';
    const long = cap.text.trim().length;
    const goesOn = sameName(prev, cap.text) && name + 1 + long <= NAME_MAX;
    name = goesOn ? name + 1 + long : long;
    return goesOn || (prev && sameNumber(prev, cap.text)) ? {...cap, text: NBSP + cap.text.trimStart()} : cap;
  });
};

const SNAP = 4;

/**
 * The frame every page starts on. A word begins a few frames before or after the cut of its scene, and the page of one
 * scene would flash over the other: a page that starts within SNAP frames of a cut starts on the cut.
 */
export const startFrames = (pages: {startMs: number}[], cuts: number[], fps: number): number[] =>
  pages.map((p) => {
    const at = Math.round((p.startMs / 1000) * fps);
    return cuts.find((cut) => Math.abs(cut - at) <= SNAP) ?? at;
  });

/** Text of the tokens as drawn: a long number may wrap after "тысяч", "миллионов", "миллиард". */
export const lineText = (tokens: {text: string}[]): string[] =>
  tokens.map((t, i) => (i > 0 && t.text.startsWith(NBSP) && isScale(bare(tokens[i - 1].text)) ? ' ' + t.text.slice(1) : t.text));
