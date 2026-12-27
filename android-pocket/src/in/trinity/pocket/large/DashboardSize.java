package in.trinity.pocket.large;

/** Bounded bitmap sizing from the launcher-supplied dp allocation, independent of data. */
final class DashboardSize {
    static boolean wide(float width,float height){
        return Float.isFinite(width)&&Float.isFinite(height)&&width>0&&height>0&&width/height>=1.42f;
    }
    static int compactHeight(float width,float height){
        if(!Float.isFinite(width)||!Float.isFinite(height)||width<=0||height<=0)return 480;
        return Math.max(360,Math.min(760,Math.round(480f*height/width)));
    }
}
