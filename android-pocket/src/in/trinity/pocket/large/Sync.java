package in.trinity.pocket.large;
import android.app.job.*;
import android.content.*;
public final class Sync extends JobService {
    static JobInfo.Builder job(Context c,int id){
        return new JobInfo.Builder(id,new ComponentName(c,Sync.class));
    }
    static void schedule(Context c,boolean immediate){
        JobScheduler jobs=c.getSystemService(JobScheduler.class);
        if(jobs.getPendingJob(27)==null)jobs.schedule(job(c,27).setPersisted(true).setPeriodic(900000).build());
        if(immediate)jobs.schedule(job(c,28).setOverrideDeadline(1000).build());
    }
    static void cancel(Context c){c.getSystemService(JobScheduler.class).cancelAll();}
    @Override public boolean onStartJob(JobParameters args){
        if(Widget.ids(this).length==0||Live.active)return false;
        Widget.refresh(this,()->jobFinished(args,false));return true;
    }
    @Override public boolean onStopJob(JobParameters args){return false;}
}
