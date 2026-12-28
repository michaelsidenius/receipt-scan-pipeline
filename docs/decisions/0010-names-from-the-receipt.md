# 10. File names are made from what was read, by rules

**Situation.** `receipt_20261224_183000.pdf` says when somebody pressed a button. For finding a receipt again, the date on it
and the shop are of use. Both are known since the text is read, but the same shop is printed in many ways, a model
sometimes takes another line for the shop, and text from outside must not decide where a file goes.

**Choice.**

- `pdf.name` is a template with `{date}` and `{merchant}`, besides `{id}`. The default stays as it was, since a name with a
  shop needs a reader.
- Names of shops are cleaned by fixed rules. One spelling for a shop comes from a list of the user (`pdf.merchants`), not
  from a model.
- A doubtful date is left out. If neither is known, the file is named after its scan.
- The PDF is shown before its text is read, as before, under the name of the scan.
- The id of the scan stays inside the PDF as its title. `receiptscan rename` uses it to find what was read, so files from
  before get new names without being read again.

**Because** a wrong date in a name is worse than none: nobody would look for the receipt there. A model asked for a tidy name
gives another one next time, and it costs time and money; a list gives the same name always. A database that connects names
and scans would be one more thing that can be lost or be wrong; the title travels with the file.

**Cost.** A shop that is not in the list is called what the receipt says, with branch or town. If a model misreads it, the
name is wrong, and there is no check for that. Names tell others who see the folder or the log more than before.
