.pragma library

var german = {
    "europe": "Europa", "germany": "Deutschland", "africa": "Afrika", "asia": "Asien",
    "antarctica": "Antarktis", "australia-oceania": "Australien und Ozeanien",
    "central-america": "Mittelamerika", "north-america": "Nordamerika",
    "south-america": "Südamerika", "russia": "Russland", "austria": "Österreich",
    "switzerland": "Schweiz", "france": "Frankreich", "italy": "Italien",
    "netherlands": "Niederlande", "belgium": "Belgien", "poland": "Polen",
    "spain": "Spanien", "denmark": "Dänemark", "czech-republic": "Tschechien"
}

function title(entry, language) {
    return language === "de" && german[entry.key] || entry.name
}

function rows(entries, expanded, query, language, rebuild, installed, folded) {
    var children = {}, result = []
    entries.forEach(function(entry) {
        var parent = entry.parent || ""
        if (!children[parent]) children[parent] = []
        children[parent].push(entry)
    })
    function visit(parent, depth, matched, path) {
        var list = children[parent] || []
        list.sort(function(a,b) { return title(a, language).localeCompare(title(b, language)) })
        list.forEach(function(entry) {
            var name = title(entry, language)
            var hit = matched || (name + " " + entry.name + " " + entry.key).toLowerCase().indexOf(query) >= 0
            var branch = entry.branch && !rebuild
            var open = query ? (folded || []).indexOf(entry.key) < 0 : expanded.indexOf(entry.key) >= 0
            var before = result.length
            var included = !rebuild || installed.indexOf(entry.key) >= 0
            if (included)
                result.push({key: entry.key, name: name, depth: rebuild ? 0 : depth, branch: branch,
                             open: open, group: path, count: (children[entry.key] || []).length})
            if (entry.branch && (open || rebuild || query))
                visit(entry.key, depth + 1, hit, path ? path + " › " + name : name)
            if (included && !hit && result.length === before + 1) result.pop()
            if (branch && !open && result.length > before + 1) result.length = before + 1
        })
    }
    visit("", 0, false, "")
    return result
}
