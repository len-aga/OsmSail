import QtQuick 2.6
import QtTest 1.2
import "../qml/RegionTree.js" as Tree

TestCase {
    name: "RegionTree"
    property var entries: [
        {key:"europe", name:"Europe", branch:true},
        {key:"germany", name:"Germany", branch:true, parent:"europe"},
        {key:"bw", name:"Baden-Württemberg", branch:true, parent:"germany"},
        {key:"ka", name:"Karlsruhe", branch:false, parent:"bw"}
    ]
    function test_expandAndSearch() {
        compare(Tree.rows(entries, [], "", "de", false, []).length, 1)
        var rows = Tree.rows(entries, ["europe","germany","bw"], "", "de", false, [])
        compare(rows[1].name, "Deutschland")
        compare(rows[3].depth, 3)
        compare(Tree.rows(entries, [], "karlsruhe", "de", false, []).length, 4)
        compare(Tree.rows(entries, [], "karlsruhe", "en", false, [], ["germany"]).length, 2)
        compare(Tree.rows(entries, [], "", "en", true, ["bw"])[0].branch, false)
    }
}
