package in.trinity.pocket.large;
import android.app.*;
import android.appwidget.*;
import android.os.*;
import android.widget.*;
import android.graphics.*;
import android.graphics.drawable.*;
import android.view.*;
import android.content.*;
import android.webkit.*;
import android.net.Uri;
import android.text.InputType;
import java.util.*;

public final class Main extends Activity {
    LinearLayout page;
    TextView status;
    WebView browser;
    int dp(int n){return Math.round(getResources().getDisplayMetrics().density*n);}
    TextView line(String s,int size,int color){
        TextView t=new TextView(this);t.setText(s);t.setTextSize(size);t.setTextColor(color);
        t.setPadding(0,dp(6),0,dp(5));page.addView(t);return t;
    }
    Button action(String label,boolean main,View.OnClickListener l){
        Button b=new Button(this);b.setText(label);b.setTextSize(15);b.setAllCaps(false);
        b.setTextColor(main?0xff101824:0xfff2f6fa);
        GradientDrawable bg=new GradientDrawable();bg.setColor(main?0xffffd47b:0xff233347);
        bg.setCornerRadius(dp(16));b.setBackground(bg);b.setOnClickListener(l);
        LinearLayout.LayoutParams params=new LinearLayout.LayoutParams(-1,dp(50));params.topMargin=dp(10);
        page.addView(b,params);return b;
    }
    @Override public void onCreate(Bundle bundle){
        super.onCreate(bundle);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        CookieManager.getInstance().setAcceptCookie(true);
        setup();
    }
    void setup(){
        ScrollView root=new ScrollView(this);
        root.setOnApplyWindowInsetsListener((v,i)->{
            v.setPadding(0,i.getSystemWindowInsetTop(),0,i.getSystemWindowInsetBottom());return i;
        });
        page=new LinearLayout(this);page.setOrientation(LinearLayout.VERTICAL);
        page.setPadding(dp(24),dp(22),dp(24),dp(28));
        root.addView(page);setContentView(root);
        ImageView icon=new ImageView(this);icon.setImageResource(R.drawable.trinity);
        page.addView(icon,dp(68),dp(68));
        line("Trinity Pocket",30,Color.WHITE).setTypeface(Typeface.DEFAULT_BOLD);
        line("Aman  /  Holdings only",15,0xffffd47b);
        status=line(Widget.detail!=null?Widget.detail:Feed.prefs(this).getString("status","Connect your Trinity account."),16,0xffbcf4da);
        if(Feed.server(this).isEmpty()){
            line("Paste your usual Trinity dashboard link. Check the address before signing in. Use your own phone only.",15,0xffc7d4e6);
            EditText field=new EditText(this);field.setSingleLine(true);field.setHint("https://your-trinity-address");
            field.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_URI);
            page.addView(field);
            action("Connect to Trinity",true,v->{
                try{
                    String site=Portfolio.origin(field.getText().toString());
                    new AlertDialog.Builder(this).setTitle("Confirm your Trinity site").setMessage(site+
                            "\n\nOnly continue if this is your usual address. Your widget will show holdings on the home screen.")
                        .setPositiveButton("Open sign-in",(d,w)->signIn(site)).setNegativeButton("Cancel",null).show();
                }catch(Exception e){status.setText("Enter the full HTTPS address.");}
            });
        }else{
            String site=Feed.server(this);
            line(site,13,0xffadbac9);
            action("Add classic widget",true,v->{
                AppWidgetManager m=getSystemService(AppWidgetManager.class);
                if(m.isRequestPinAppWidgetSupported()&&m.requestPinAppWidget(new ComponentName(this,Widget.class),null,null))return;
                status.setText("Long-press Home → Widgets → Trinity Pocket.");
            });
            action("Add dashboard widget",true,v->{
                AppWidgetManager m=getSystemService(AppWidgetManager.class);
                if(m.isRequestPinAppWidgetSupported()&&m.requestPinAppWidget(new ComponentName(this,DashboardWidget.class),null,null))return;
                status.setText("Long-press Home → Widgets → Trinity Pocket Dashboard.");
            });
            action("Refresh now",false,v->sync());
            action("Widget settings",false,v->widgetSettings());
            Button live=action(Live.active?"Stop frequent updates":"1-minute updates for 2 hours",false,null);
            live.setOnClickListener(v->{
                if(Feed.prefs(this).getBoolean("hide",false)){status.setText("Turn off privacy mode first.");return;}
                if(Live.active){stopService(new Intent(this,Live.class));live.setText("1-minute updates for 2 hours");}
                else{
                    startForegroundService(new Intent(this,Live.class));live.setText("Stop frequent updates");
                }
            });
            Switch privacy=new Switch(this);privacy.setText("Privacy mode  ·  logo only");privacy.setTextSize(15);
            privacy.setChecked(Feed.prefs(this).getBoolean("hide",false));
            page.addView(privacy,-1,dp(56));
            privacy.setOnCheckedChangeListener((v,on)->{
                Feed.prefs(this).edit().putBoolean("hide",on).apply();
                if(on){stopService(new Intent(this,Live.class));Widget.clear(this,"Privacy mode · logo only");setup();}
                else sync();
            });
            action("Sign in again",false,v->signIn(site));
            action("Disconnect this phone",false,v->{
                stopService(new Intent(this,Live.class));Widget.clear(this,"Disconnected");
                Feed.prefs(this).edit().clear().apply();
                CookieManager.getInstance().removeAllCookies(ok->CookieManager.getInstance().flush());
                WebStorage.getInstance().deleteAllData();setup();
            });
        }
        action("Check app update",false,v->checkAppUpdate((Button)v));
        line("Choose the widget frames and rotation interval in Widget settings. TODAY and TOTAL use your actual cash-flow-adjusted account; optional PF is the original holdings-only daily return. EMA alerts are informational, not trade orders.",14,0xffbdcadb);
        line("Times are IST. A date marks a closing or older reading. A dash means a quote is missing. Android schedules background sync roughly every 15 minutes and may delay it.",13,0xffa1b3c9);
        line("This companion uses its own Trinity sign-in session. Disconnect removes its local session. Your regular Trinity app stays separate.",13,0xffa1b3c9);
    }
    void checkAppUpdate(Button button){
        button.setEnabled(false);button.setText("Checking app version…");
        new Thread(()->{
            PocketUpdates.Candidate candidate=null;String error=null;
            try{candidate=PocketUpdates.check(getPackageManager().getPackageInfo(getPackageName(),0).versionCode);}
            catch(Exception ignored){error="Could not check GitHub releases. Try again later.";}
            final PocketUpdates.Candidate update=candidate;final String failure=error;
            runOnUiThread(()->{
                if(isDestroyed()||isFinishing()||browser!=null)return;
                button.setEnabled(true);button.setText("Check app update");
                AlertDialog.Builder dialog=new AlertDialog.Builder(this).setTitle("Trinity Pocket update");
                if(failure!=null)dialog.setMessage(failure).setPositiveButton("OK",null);
                else if(update==null)dialog.setMessage("You are on the latest available version.").setPositiveButton("OK",null);
                else dialog.setMessage("A newer signed build is available (build "+update.code+"). Download it and choose Update in Android. No uninstall is needed for releases signed by the same key.")
                    .setNegativeButton("Later",null).setPositiveButton("Download update",(d,w)->{
                        try{startActivity(new Intent(Intent.ACTION_VIEW,Uri.parse(update.url)));}
                        catch(ActivityNotFoundException e){status.setText("No browser is available to open the update.");}
                    });
                dialog.show();
            });
        },"trinity-app-update").start();
    }
    void widgetSettings(){
        Set<String> selected=new HashSet<>(Feed.prefs(this).getStringSet("frames",Rotation.DEFAULTS));
        LinearLayout form=new LinearLayout(this);form.setOrientation(LinearLayout.VERTICAL);form.setPadding(dp(18),dp(8),dp(18),dp(8));
        for(int i=0;i<Rotation.KEYS.length;i++){
            final String key=Rotation.KEYS[i];
            CheckBox check=new CheckBox(this);check.setText(Rotation.LABELS[i]);check.setChecked(selected.contains(key));
            check.setOnCheckedChangeListener((button,on)->{if(on)selected.add(key);else selected.remove(key);});form.addView(check);
        }
        TextView label=new TextView(this);label.setText("Rotation interval");form.addView(label);
        RadioGroup choices=new RadioGroup(this);choices.setOrientation(RadioGroup.HORIZONTAL);form.addView(choices);
        int[] speeds={3,5,10};int current=Rotation.seconds(Feed.prefs(this).getInt("interval",3));
        for(int speed:speeds){
            RadioButton b=new RadioButton(this);b.setId(speed);b.setText(speed+" sec");choices.addView(b);
            if(speed==current)choices.check(speed);
        }
        ScrollView scroll=new ScrollView(this);scroll.addView(form);
        new AlertDialog.Builder(this).setTitle("Widget settings").setView(scroll)
            .setNegativeButton("Cancel",null).setPositiveButton("Save",(dialog,which)->{
                Feed.prefs(this).edit().putStringSet("frames",new HashSet<>(selected)).putInt("interval",Rotation.seconds(choices.getCheckedRadioButtonId())).apply();
                Widget.settingsChanged(this);status.setText("Widget preferences saved");
            }).show();
    }
    void sync(){
        status.setText("Checking holdings…");
        Widget.refresh(this,()->{if(!isDestroyed()&&browser==null)status.setText(Widget.detail!=null?Widget.detail:Feed.prefs(this).getString("status",""));});
    }
    void signIn(String site){
        stopService(new Intent(this,Live.class));Widget.clear(this,"Sign in as Aman to connect.");
        browser=new WebView(this);
        browser.setOnApplyWindowInsetsListener((v,i)->{v.setPadding(0,i.getSystemWindowInsetTop(),0,i.getSystemWindowInsetBottom());return i;});
        setContentView(browser);
        WebSettings settings=browser.getSettings();
        settings.setAllowFileAccess(false);settings.setAllowContentAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setCacheMode(WebSettings.LOAD_NO_CACHE);
        settings.setJavaScriptEnabled(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(browser,false);
        browser.setWebViewClient(new WebViewClient(){
            private void signedIn(WebView v){
                v.post(()->{
                    if(browser!=v)return;
                    CookieManager.getInstance().flush();
                    Feed.prefs(Main.this).edit().putString("server",site).apply();
                    closeBrowser();sync();
                });
            }
            @Override public void onPageStarted(WebView v,String url,Bitmap favicon){
                if((site+"/").equals(url)){v.stopLoading();signedIn(v);}
            }
            @Override public boolean shouldOverrideUrlLoading(WebView v,WebResourceRequest request){
                Uri uri=request.getUrl();
                if(!request.isForMainFrame()||!site.equals(uri.getScheme()+"://"+uri.getEncodedAuthority()))return true;
                if("/".equals(uri.getPath())){
                    signedIn(v);
                    return true;
                }
                return !"/login".equals(uri.getPath());
            }
        });
        browser.loadUrl(site+"/login");
    }
    void closeBrowser(){
        WebView v=browser;browser=null;setup();if(v!=null){v.stopLoading();v.clearCache(true);v.destroy();}
    }
    @Override public void onBackPressed(){if(browser!=null)closeBrowser();else super.onBackPressed();}
    @Override public void onDestroy(){if(browser!=null){browser.destroy();browser=null;}super.onDestroy();}
}
