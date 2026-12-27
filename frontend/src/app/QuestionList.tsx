// A list of Questions: each one's subject, linked to its page, then its type and number,
// and what the list does not already say: its Ministry, its answer date, its askers. A
// joint Question can have dozens of askers: of a long list the first few are named, then
// the rest counted and linked to its page, which names them all. The subject is shown; the
// question and answer are linked from its page (ADR 0004). Lists as long as this one do not
// prefetch: every page is rendered on request, so each link scrolled past would cost a read
// API call.
import Link from "next/link";
import type { QuestionBrief } from "@/lib/api";
import { formatShortDate } from "@/lib/dates";
import { format, getMessages, list, pluralCount } from "@/lib/messages";
import { Formatted } from "./Formatted";

const m = getMessages();

/** How many askers a shortened list names, counting the Member whose own list it is. */
const NAMED = 3;
/** The fewest names worth leaving out: the link in their place is bigger than three names. */
const FEWEST_UNNAMED = 4;

/** "A, B, C and 12 others", the others linked to the Question's page, which names everyone. */
function Askers({ question, asker }: { question: QuestionBrief; asker?: string }) {
  const names = question.askers.filter((a) => a.slug !== asker).map((a) => a.name);
  if (names.length === 0) return null;
  const named = names.slice(0, asker ? NAMED - 1 : NAMED);
  const unnamed = names.length - named.length;
  const shortened = unnamed >= FEWEST_UNNAMED;
  const askers = list(shortened ? [...named, "{others}"] : names);
  const message = asker ? format(m.questions.with, { names: askers }) : askers;
  if (!shortened) return <small>{message}</small>;
  const others = (
    <Link href={`/questions/${question.slug}`} prefetch={false}>
      {pluralCount(m.questions.others, unnamed)}
    </Link>
  );
  return (
    <small>
      <Formatted message={message} values={{ others }} />
    </small>
  );
}

export function QuestionList({
  questions,
  ministry = true,
  date = true,
  asker,
}: {
  questions: QuestionBrief[];
  ministry?: boolean;
  date?: boolean;
  /** On a Member's own list: their page, so that only the other askers are named. */
  asker?: string;
}) {
  return (
    <ul className="list questions">
      {questions.map((q) => {
        const details = [
          format(m.question.short, { type: m.question.types[q.type], number: q.number }),
          ...(ministry ? [q.ministry?.name ?? q.ministry_as_given] : []),
          ...(date ? [formatShortDate(q.answer_date)] : []),
        ];
        return (
          <li key={q.slug}>
            <Link className="lead" href={`/questions/${q.slug}`} prefetch={false}>
              {q.subject}
            </Link>
            <small>{details.join(" · ")}</small>
            <Askers question={q} asker={asker} />
          </li>
        );
      })}
    </ul>
  );
}
