package in.trinity.pocket.large;
import java.util.*;
/** Pure selection policy. Alerts override selection order, never privacy. */
final class Rotation {
    static final String[] KEYS={"logo","day","holdings","breadth","health","ema","overall","gift","basket"};
    static final String[] LABELS={"Original Trinity logo","Today's account return","Individual holdings","Market breadth","Strategy health · holdings EMA","EMA breakdown priority","Overall account return","GIFT Nifty · when available","Holdings-only daily PF (legacy)"};
    static final Set<String> DEFAULTS=Collections.unmodifiableSet(new LinkedHashSet<>(Arrays.asList(KEYS).subList(0,8)));
    static int seconds(int n){return n==5||n==10?n:3;}
    static List<Portfolio.Face> choose(List<Portfolio.Face> faces,Set<String> enabled,boolean privateMode){
        if(privateMode)return Collections.emptyList();
        List<Portfolio.Face> normal=new ArrayList<>(),alerts=new ArrayList<>();
        for(Portfolio.Face f:faces){
            if(!enabled.contains(f.kind))continue;
            if("ema".equals(f.kind))alerts.add(f);
            else normal.add(f);
        }
        // A genuine alert is shown every other frame; retain normal information.
        if(alerts.isEmpty())return normal;
        List<Portfolio.Face> result=new ArrayList<>();
        int count=Math.max(normal.size(),alerts.size());
        for(int i=0;i<count;i++){
            result.add(alerts.get(i%alerts.size()));
            if(i<normal.size())result.add(normal.get(i));
        }
        return result;
    }
}
