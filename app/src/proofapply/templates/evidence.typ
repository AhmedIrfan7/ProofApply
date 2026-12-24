#let data = json(bytes(sys.inputs.data))

#set document(title: "Evidence for " + data.name, author: data.name)
#set page(paper: "a4", margin: 2cm, numbering: "1 / 1")
#set text(font: "Libertinus Serif", size: 10.5pt, lang: "en")
#show heading.where(level: 1): set text(size: 16pt)
#show heading.where(level: 2): it => block(above: 1.4em, below: 0.8em, text(size: 12.5pt, it.body))
#show link: set text(fill: rgb("#0b57a4"))

= Evidence for #data.name

Application for #data.job. This page shows the code behind each technical claim. Every link opens
the exact lines at a fixed version, so later changes do not affect it.

#if data.claims.len() > 0 [
  == Claims
  #for (number, claim) in data.claims.enumerate(start: 1) {
    block(above: 1.2em, breakable: true)[
      #block(sticky: true, strong[#number. #claim.text])
      Project: #claim.project, version #claim.commit \
      Written by the applicant: #claim.role \
      Result: #claim.verdict
      #for place in claim.places [
        - #if place.link != none { link(place.link, place.where) } else { place.where }
          #block(above: 0.5em, text(size: 8.5pt, raw(place.text)))
      ]
    ]
  }
]

#if data.skills.len() > 0 [
  == Skills
  Fixed rules found each of these imported and used in code, without an AI model.
  #for skill in data.skills [
    - #skill.name: #if skill.link != none { link(skill.link, skill.project + ", " + skill.place) } else [#skill.project, #skill.place]
  ]
]

#if data.stated.len() > 0 [
  == Self-reported
  The applicant states these. We did not check them.
  #for item in data.stated [- #item]
]
