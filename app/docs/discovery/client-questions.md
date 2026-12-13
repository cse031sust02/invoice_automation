# Open Questions and Assumptions

Things I'd ask the client before building. I don't have answers yet, so I'm going with these assumptions for now.

| Question | Assumption | Why |
|---|---|---|
| Who is going to use this, and how? | A web app, so the accounting team can open it from a PC or a phone. Probably 1–3 people, a few hundred invoices a month, busiest at month-end. | Right now they type every invoice in by hand. |
| How do invoices come in? | Upload them in the browser. | Easiest way to start. Email or a shared folder can come later. |
| Should we register the invoices automatically? | No. Someone checks the batch and confirms it with one click. | A typo almost caused a double payment. One click still saves most of the time, and a person stays responsible. |
| What if handwriting changes a printed value? Which one wins? | Let a person pick. Show both values next to the image. | It could be a change the supplier agreed to, or just someone's note. If we guess wrong, the payment is wrong. |
| What if the printed total doesn't match the lines? | Flag it. The person either accepts our calculated total or asks the supplier. | We can't know which number the supplier actually expects. |
| What if the supplier isn't in the partner master? | Can't register. Show the name and registration number so staff can add the supplier, then try again. | The accounting API can't create partners. |
| Same invoice number from the same supplier? | Treat it as a duplicate, every time. | That's how the accounting system itself works, and duplicates are the biggest risk here. |
| What if there's no unit printed? | Use 式 and add a note. | The API needs a unit, and 式 is the usual one for lump sums. |
