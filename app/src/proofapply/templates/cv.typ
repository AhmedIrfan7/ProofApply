// One column, real text and plain headings, so that hiring software can read it.
#let data = json(bytes(sys.inputs.data))

#set document(title: data.name + " - CV", author: data.name)
#set page(paper: "a4", margin: (x: 1.8cm, y: 1.6cm))
#set text(font: "Libertinus Serif", size: 10.5pt, lang: "en")
#set par(leading: 0.6em, justify: false)
#set list(indent: 0.4em, spacing: 0.55em)
#show heading.where(level: 1): it => {
  set text(size: 11.5pt)
  block(above: 1.2em, below: 0.7em, width: 100%, stroke: (bottom: 0.6pt), inset: (bottom: 0.3em), it.body)
}

#let short(url) = url.replace("https://", "").trim("/")
#let entry(item) = block(breakable: false, below: 0.9em)[
  #strong(item.title), #item.place #h(1fr) #item.dates
  #for detail in item.details [- #detail]
]

#align(center)[
  #text(size: 19pt, weight: "bold", data.name)
  #v(-0.4em)
  #(data.contact + data.links.map(url => link(url, short(url)))).join("  |  ")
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
      #if item.link != none [ #h(1fr) #link(item.link, short(item.link))]
      #for bullet in item.bullets [- #bullet]
    ]
  }
]

#if data.skills.len() + data.other_skills.len() > 0 [
  = Skills
  #if data.skills.len() > 0 [Technologies: #data.skills.join(", ")]
  #if data.other_skills.len() > 0 [#parbreak() Other: #data.other_skills.join(", ")]
]

#if data.experience.len() > 0 [
  = Experience
  #for item in data.experience { entry(item) }
]
