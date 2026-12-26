import java.io.RandomAccessFile;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Base64;
import java.util.HashMap;
import java.util.Locale;
import net.osmand.binary.BinaryMapIndexReader;
import net.osmand.data.LatLon;
import net.osmand.router.RoutePlannerFrontEnd;
import net.osmand.router.RouteSegmentResult;
import net.osmand.router.RoutingConfiguration;
import net.osmand.router.RoutingConfiguration.RoutingMemoryLimits;
import net.osmand.router.TurnType;

public class ObfRouter {
    public static void main(String[] args) throws Exception {
        String profile = args[0];
        Double bearing = args[1].equals("-") ? null : Math.toRadians(Double.parseDouble(args[1]));
        int mapCount = Integer.parseInt(args[2]);
        var points = new ArrayList<LatLon>();
        for (int i = 3 + mapCount; i < args.length; i += 2)
            points.add(new LatLon(Double.parseDouble(args[i]), Double.parseDouble(args[i + 1])));

        var inputs = new ArrayList<RandomAccessFile>();
        var maps = new BinaryMapIndexReader[mapCount];
        try {
            for (int i = 0; i < mapCount; i++) {
                var file = Path.of(args[i + 3]).toFile();
                var input = new RandomAccessFile(file, "r");
                inputs.add(input);
                maps[i] = new BinaryMapIndexReader(input, file);
            }
            var planner = new RoutePlannerFrontEnd();
            for (int leg = 1; leg < points.size(); leg++) {
                var config = RoutingConfiguration.getDefault().build(profile, leg == 1 ? bearing : null,
                    new RoutingMemoryLimits(256, 64), new HashMap<>());
                var context = planner.buildRoutingContext(config, null, maps);
                var result = planner.searchRoute(context, points.get(leg - 1), points.get(leg), null);
                if (!result.isCorrect() || result.getList().isEmpty())
                    throw new IllegalStateException("No route in the supplied offline maps");
                for (RouteSegmentResult segment : result.getList())
                    writeSegment(segment);
                System.out.println("OSMSAIL_LEG");
            }
        } finally {
            for (var input : inputs) input.close();
        }
    }

    private static void writeSegment(RouteSegmentResult segment) {
        var road = segment.getObject();
        TurnType turn = segment.getTurnType();
        String maneuver = turn == null || turn.isSkipToSpeak() ? ""
                          : turn.isRoundAbout() ? "roundabout" : turn.toXmlString();
        int exit = turn != null && turn.isRoundAbout() ? turn.getExitOut() : 0;
        System.out.printf(Locale.ROOT, "OSMSAIL_SEG\t%s\t%s\t%s\t%s\t%d\t%.3f%n",
            encoded(road.getHighway()), encoded(segment.getRef("de", false)), encoded(road.getName("de")),
            maneuver, exit, segment.getSegmentTime());
        int end = segment.getEndPointIndex();
        int direction = segment.getStartPointIndex() <= end ? 1 : -1;
        for (int index = segment.getStartPointIndex(); ; index += direction) {
            System.out.printf("OSMSAIL_PT\t%d\t%d%n", road.getPoint31XTile(index), road.getPoint31YTile(index));
            if (index == end) break;
        }
    }

    private static String encoded(String value) {
        return value == null ? "" : Base64.getEncoder().encodeToString(value.getBytes(StandardCharsets.UTF_8));
    }
}
