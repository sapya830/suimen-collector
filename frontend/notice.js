/* ご利用にあたって（/pc・/lab 共通）。初回だけ自動で表示し、同意後は「ⓘ」ボタンから見返す。2026-12-10 */
(function(){
  var KEY='suimen:consent', VER='1';
  var css='#ntc{position:fixed;inset:0;background:rgba(15,23,42,.55);z-index:100;display:flex;align-items:center;justify-content:center;padding:16px}'+
    '#ntc .bx{background:#fff;color:#1d2733;border-radius:12px;max-width:520px;width:100%;max-height:90vh;overflow:auto;padding:18px 18px 14px;box-shadow:0 10px 30px rgba(0,0,0,.25);font-size:14px;line-height:1.6}'+
    '#ntc h2{margin:0 0 8px;font-size:17px;color:#0b3d6e}#ntc ul{margin:0 0 10px;padding-left:20px}#ntc li{margin:4px 0}'+
    '#ntc .ft{display:flex;gap:8px;justify-content:flex-end;margin-top:8px}#ntc button{border:0;border-radius:8px;padding:8px 16px;font:inherit;font-weight:700;background:#0b3d6e;color:#fff}'+
    '#ntc .sm{color:#5f6b7a;font-size:12px}';
  var html='<div class="bx" role="dialog" aria-modal="true"><h2>ご利用にあたって</h2><ul>'+
    '<li>このサイトに舟券の購入機能はありません。購入するときは公式の投票サービスで、ご自身の判断で行ってください。</li>'+
    '<li>表示している予想・確率・解説・集計は、過去データと統計モデルによる参考情報です。的中や利益を保証するものではありません。</li>'+
    '<li>舟券には約25%の控除（払戻に回らない分）があり、全部の目を買うと回収率は約75%になります。AIの期待値が高い目だけを買う方法も、締切1分前のオッズで検証した回収率は62〜69%でした。</li>'+
    '<li>オッズは取得した時点の値で、締切まで変わります。確定した払戻金とは異なることがあります。</li>'+
    '<li>過去の集計で回収率が高く見える条件や出目も、偶然の場合が多く、これからも続くとは限りません。</li>'+
    '<li>マイ買い目や設定は、この端末のブラウザの中だけに保存されます。</li>'+
    '<li>舟券は20歳以上から購入できます。無理のない範囲で楽しんでください。</li>'+
    '</ul><div class="sm">この内容は、画面上部の「ⓘ」からいつでも見られます。</div><div class="ft"><button id="ntcOk">同意して使う</button></div></div>';
  function show(){
    if(document.getElementById('ntc')) return;
    if(!document.getElementById('ntcCss')){var s=document.createElement('style');s.id='ntcCss';s.textContent=css;document.head.appendChild(s);}
    var d=document.createElement('div');d.id='ntc';d.innerHTML=html;document.body.appendChild(d);
    document.getElementById('ntcOk').onclick=function(){try{localStorage.setItem(KEY,VER);}catch(e){}d.remove();};
  }
  window.showNotice=show;
  var seen=null;try{seen=localStorage.getItem(KEY);}catch(e){}
  if(seen!==VER){ if(document.readyState==='loading') document.addEventListener('DOMContentLoaded',show); else show(); }
})();
