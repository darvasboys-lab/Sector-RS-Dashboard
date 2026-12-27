package in.trinity.pocket.large;
public final class DashboardSizeTest {
    public static void main(String[] args){
        check(!DashboardSize.wide(140,140),"square");
        check(!DashboardSize.wide(140,210),"tall 2x2");
        check(DashboardSize.wide(280,140),"legacy 4x2");
        check(DashboardSize.compactHeight(140,140)==480,"square");
        check(DashboardSize.compactHeight(140,210)==720,"tall");
        check(DashboardSize.compactHeight(160,120)==360,"short");
        check(DashboardSize.compactHeight(10,1000)==760,"memory bound");
        check(DashboardSize.compactHeight(0,0)==480,"unknown");
        check(DashboardSize.compactHeight(Float.NaN,100)==480,"invalid");
        System.out.println("PASS: square, tall, legacy wide and bounded launcher sizes");
    }
    static void check(boolean ok,String message){if(!ok)throw new AssertionError(message);}
}
