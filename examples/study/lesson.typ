// 轻量讲义用 JSON 读取纯文本，正文和模型提示不作为 Typst 代码执行。
#let note = json("lesson.json")
#let blue = rgb("0e5384")
#let teal = rgb("167c78")
#let red = rgb("b71c1c")
#let course = note.course
#let title = "期末复习资料"
#let rule(color, width: 0.6pt) = line(length: 100%, stroke: width + color)
#set document(title: course + " · " + note.title, author: note.author)
#set text(lang: "zh", font: ("Source Han Sans SC", "Microsoft YaHei", "SimSun", "Noto Sans CJK SC"), size: 10.5pt)
#set par(justify: true, leading: 0.74em, spacing: 0.62em)
#set page(
  paper: "a4",
  margin: (x: 22mm, top: 24mm, bottom: 23mm),
  header: context [
    #set text(size: 9pt)
    #if note.slides {
      let sections = query(heading.where(level: 1).before(here(), inclusive: true))
      if sections.len() > 0 { sections.last().body } else if note.toc { [目录] } else { course }
    } else { course } #h(1fr) #title
    #v(1mm)
    #rule(blue)
  ],
  footer: context [
    #if note.credit != "" {
      if note.logo {
        box(baseline: 0.87mm, image("credit.pdf", width: 4.1mm))
        h(1.25mm)
      }
      text(size: 9pt, note.credit + "  &  ")
    }
    #text(font: "Parisienne", size: 12pt, fill: rgb("007fff"), note.author)
    #h(1fr) #text(size: 9pt, counter(page).display())
  ],
)
#align(center)[
  #text(size: 22pt, weight: "bold", fill: blue, if note.slides { note.title } else { title })
  #v(3mm)
  #if note.slides { [课程：] }#course
  #v(3mm)
  #if note.slides { [基于课程 PPT 整理] } else {
    text(size: 9pt)[#note.label　#note.source　　#datetime.today().display("[year] 年 [month] 月 [day] 日")]
  }
]
#v(4mm)
#rule(blue)
#v(4mm)
#if note.sections.len() > 0 { text(fill: blue, weight: "bold", size: 14pt)[一、　#note.title] }
#let chapter-number(..args) = {
  let vals = args.pos()
  if vals.len() == 1 { numbering("一、", vals.first()) } else { numbering("1.1", ..vals) }
}
#if note.toc {
  set text(fill: blue)
  show outline.entry.where(level: 1): set text(weight: "bold")
  outline(title: [目录], depth: note.depth, indent: 1.5em)
  pagebreak()
}
#let source(b) = if "source" in b {
  text(size: 8pt, weight: "regular", fill: rgb("687480"), "\u{a0}" + b.source)
}
#let reading(b) = {
  for (i, row) in b.reading.enumerate() {
    let last = i + 1 == b.reading.len()
    let body = [#strong(row.lead)#row.body#if last { source(b) }]
    if row.bullet {
      par(hanging-indent: 1.4em)[#box(width: 1.4em)[#text(fill: teal)[•]]#body]
    } else if not last and row.body.ends-with("：") and b.reading.at(i + 1).bullet {
      block(sticky: true, below: 0.3em, body)
    } else { par(body) }
  }
}
#for b in note.blocks {
  if b.kind in ("section", "topic") {
    let major = b.kind == "section"
    show heading: it => block(sticky: true, width: 100%)[
      #text(fill: blue, size: if major { 15pt } else { 12pt }, it)
      #if b.ref != "" { h(1fr); text(size: 9pt, fill: rgb("596472"), weight: "regular", b.ref) }
    ]
    heading(level: if major { 1 } else { 2 }, numbering: chapter-number, b.text)
  } else if b.kind == "figure" {
    block(width: 100%, breakable: false, above: 6pt, below: 6pt)[
      #align(center)[
        #image(b.file, width: b.width * 100%)
        #v(2pt)
        #text(size: 9pt, fill: rgb("596472"), b.text)
      ]
    ]
  } else if b.kind == "table" {
    set text(size: 9.5pt)
    table(columns: b.widths.map(w => w * 1fr), stroke: none, inset: (left: 0pt, right: 5pt, y: 4pt),
      table.hline(stroke: 0.85pt),
      ..b.rows.enumerate().map(((i, row)) => {
        if i == 0 and b.header {
          (table.header(..row, table.hline(stroke: 0.45pt)),)
        } else { row }
      }).flatten(),
      table.hline(stroke: 0.85pt))
    if "source" in b { align(right, source(b)) }
  } else if b.kind in ("label", "minor") {
    block(width: 100%, sticky: true, above: 0.8em, below: 0.55em)[
      #text(weight: "bold", fill: blue, b.text)
      #if b.at("ref", default: "") != "" { h(1fr); text(size: 9pt, fill: rgb("596472"), b.ref) }
    ]
  } else if b.kind in ("focus", "warning", "answers", "exam", "definition", "example") {
    let color = (focus: blue, warning: red, answers: teal, exam: teal, definition: blue, example: blue).at(b.kind)
    block(width: 100%, inset: (y: 4pt), stroke: (top: 1pt + color, bottom: 1pt + color))[
      #block(width: 100%, sticky: true, inset: (bottom: 2pt), below: 4pt, stroke: (bottom: 0.45pt + color))[
        #text(fill: color, weight: "bold", b.lead)
      ]
      #if "reading" in b { reading(b) } else {
        for line in b.text.split("\n") { par(if b.kind == "warning" { "• " + line } else { line }) }
      }
    ]
  } else if "reading" in b {
    reading(b)
  } else if b.kind == "caption" {
    par(text(size: 9pt, fill: rgb("596472"), b.text))
  } else if b.kind == "item" {
    par(hanging-indent: 2em)[#b.text#source(b)]
  } else {
    par()[#h(2em)#text(weight: "bold", b.lead)#b.text#source(b)]
  }
}
#for section in note.sections {
  let color = if section.box == "mistakebox" { red }
    else if section.box in ("exambox", "answerbox") { teal }
    else { blue }
  block(width: 100%, above: 2.6mm, below: 2.6mm, inset: (y: 1.4mm),
        stroke: (top: 1pt + color, bottom: 0.6pt + color))[
    #block(width: 100%, sticky: true, inset: (bottom: 1mm), below: 1.3mm,
           stroke: (bottom: 0.45pt + color))[
      #text(fill: color, weight: "bold", size: 11pt, section.title)
    ]
    #for row in section.lines {
      for (i, part) in row.enumerate() {
        if calc.odd(i) { text(font: "Libertinus Serif", size: 11.5pt, part.trim("$").replace("-", "−")) }
        else { text(part) }
      }
      parbreak()
    }
  ]
}
