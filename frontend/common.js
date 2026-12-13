/* 水面読み 共通部品（/m・/pc・/lab）。2026-12-13 UI刷新 第1段階。
   window.SX に、文字の整形・艇番バッジ・状態表示・スケルトン・再試行つきエラーをまとめる。 */
(function(){
  var esc=function(s){return String(s==null?'':s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});};
  var retryFns={}, seq=0;
  var SX={
    esc:esc,
    pct:function(x,d){return x==null?'—':(x*100).toFixed(d==null?1:d)+'%';},
    yen:function(x){return x==null?'—':Number(x).toLocaleString()+'円';},
    // 艇番バッジ。cls は画面ごとの色クラス接頭辞（m は 'ln'、pc/lab は 'l'）
    lane:function(n,cls){return '<span class="lane '+(cls||'l')+n+'">'+n+'</span>';},
    // 状態表示。level: info（情報）/ warn（注意：起こりうる状態）/ err（異常：失敗・劣化）
    state:function(level,msg){return '<div class="sx-state '+level+'" role="'+(level==='err'?'alert':'status')+'"><span>'+msg+'</span></div>';},
    // スケルトン。n 枚のカード型。caption は下に小さく出す説明
    skeleton:function(n,caption,tall){var h='<div class="sx-skel-wrap" aria-busy="true" aria-label="読み込み中">';
      for(var i=0;i<(n||3);i++) h+='<span class="sx-skel sx-skel-card'+(tall?' tall':'')+'"></span>';
      return h+(caption?'<div class="sx-skel-cap">'+esc(caption)+'</div>':'')+'</div>';},
    // 再試行ボタンつきのエラー。fn は押されたときに呼ぶ関数
    fail:function(msg,fn){var id='sxr'+(++seq); if(fn) retryFns[id]=fn;
      return '<div class="sx-state err" role="alert"><span>'+esc(msg)+'</span>'+(fn?'<button class="btn sm sx-retry" data-sxr="'+id+'">再試行</button>':'')+'</div>';}
  };
  document.addEventListener('click',function(e){var b=e.target.closest&&e.target.closest('[data-sxr]'); if(!b) return;
    var f=retryFns[b.getAttribute('data-sxr')]; if(f){ b.disabled=true; b.textContent='再読み込み中…'; try{ f(); }catch(_){} }});
  window.SX=SX;
})();
