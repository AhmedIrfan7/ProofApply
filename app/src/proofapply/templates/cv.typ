// One column, real text and plain headings, so that hiring software can read it.
#let data = json(bytes(sys.inputs.data))

#set document(title: data.name + " - CV", author: data.name)
#set page(paper: "a4", margin: (x: 1.8cm, y: 1.6cm))
#set text(font: "Libertinus Serif", size: data.size * 1pt, lang: "en")
#set par(leading: 0.6em, justify: false)
#set list(indent: 0.4em, spacing: 0.55em)
#show heading.where(level: 1): it => {
  set text(size: data.size * 1.1pt)
  block(above: 1.2em, below: 0.7em, width: 100%, stroke: (bottom: 0.6pt), inset: (bottom: 0.3em), it.body)
}

#let short(url) = url.replace("https://", "").replace(regex("^www\\."), "").trim("/")
#let entry(item) = block(breakable: false, below: 0.9em)[
  #strong(item.title), #item.place #h(1fr) #item.dates
  #for detail in item.details [- #detail]
]

#align(center)[
  #text(size: 1.8em, weight: "bold", data.name)
  #v(-0.4em)
  // Boxes keep an address on one line.
  #data.contact.map(it => box(it)).join("  |  ")
  #if data.links.len() > 0 [\ #data.links.map(url => box(link(url, short(url)))).join("  |  ")]
]

#if data.education.len() > 0 [
  = Education
  #for item in data.education { entry(item) }
]

#if data.projects.len() > 0 [
  = Projects
  #for item in data.projects {
    block(below: 1em)[
      #strong(item.name)
      #if item.role != none [ (#item.role)]
      #h(1fr) #box(item.period) \
      #text(size: 0.9em)[
        #if item.link != none [#link(item.link, short(item.link)) \ ]
        #emph(item.technologies.join(", "))
      ]
      #for bullet in item.bullets [- #bullet]
    ]
  }
]

#let skills = (
  ("Languages", data.languages),
  ("Libraries and tools", data.tools),
  ("Other", data.other_skills),
).filter(it => it.at(1).len() > 0)

#if skills.len() > 0 [
  = Skills
  #skills.map(it => [#strong(it.at(0)): #it.at(1).join(", ")]).join(linebreak())
]

#if data.experience.len() > 0 [
  = Experience
  #for item in data.experience { entry(item) }
]

#context [#metadata(counter(page).final().first()) <pages>]
