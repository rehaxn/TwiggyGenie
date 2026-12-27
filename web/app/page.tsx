"use client";
import {useEffect,useRef,useState} from "react";
import {ArrowUp, ArrowUpRight, ChevronDown, CircleUserRound, Clock3, Flame, IndianRupee, Leaf, MapPin, ShoppingBag, SlidersHorizontal, X, Activity, Check, TriangleAlert} from "lucide-react";
import Account,{type Profile} from "./Account";
import Cart,{type CartData,type OrderData} from "./Cart";
import Genie from "./Genie";

type User = {token:string;profile:Profile;guest:boolean};
type Step = {tool:string;ms:number;ok:boolean};
type Turn = {question:string;answer:string;steps:Step[];pending?:boolean};
const defaults:Profile={city:"Bengaluru",budget:500,allergens:[],diet:"nonveg"};
const cards=[["Spicy paneer","Recommend spicy paneer"],["Chicken picks","Recommend chicken under 300"],["Masala dosa","Recommend masala dosa"],["Something sweet","Recommend a dessert"]];
const prompts=[
  {icon:IndianRupee,label:"Under ₹200",query:"Recommend something under ₹200"},
  {icon:Leaf,label:"Vegetarian",query:"Recommend vegetarian food"},
  {icon:Clock3,label:"In 30 min",query:"Recommend food in 30 minutes"},
  {icon:Flame,label:"Spicy",query:"Recommend spicy food"},
];
const headers=(token:string)=>({Authorization:"Bearer "+token,"Content-Type":"application/json"});
async function get<T,>(path:string,token:string):Promise<T>{
  const res=await fetch("/api/"+path,{headers:headers(token),cache:"no-store"});
  if(!res.ok)throw new Error("Unable to load "+path);
  return res.json();
}
async function start():Promise<User>{
  let token=sessionStorage.getItem("genie");
  if(token){
    const response=await fetch("/api/profile",{headers:headers(token),cache:"no-store"});
    if(response.ok)return {token,profile:await response.json(),guest:sessionStorage.getItem("guest")==="1"};
    if(response.status!==401) throw new Error("Service unavailable");
  }
  const res=await fetch("/api/eval/token",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(defaults)});
  if(!res.ok) throw new Error("Service unavailable");
  return {token:(await res.json()).token,profile:defaults,guest:true};
}
export default function Home(){
  const [user,setUser]=useState<User|null>(null), [account,setAccount]=useState(false), [drawer,setDrawer]=useState(false);
  const [cart,setCart]=useState<CartData|null>(null), [order,setOrder]=useState<OrderData|null>(null);
  const [busy,setBusy]=useState(false),[question,setQuestion]=useState(""),[turns,setTurns]=useState<Turn[]>([]);
  const [error,setError]=useState("");
  const thread=useRef<HTMLDivElement>(null), started=useRef(false), sending=useRef(false);
  const token=user?.token??"";
  function changed(token:string,profile:Profile,guest:boolean){
    sessionStorage.setItem("genie",token);sessionStorage.setItem("guest",guest?"1":"0");
    setUser({token,profile,guest});setTurns([]);setQuestion("");setError("");setDrawer(false);
    setCart(null);setOrder(null);
  }
  useEffect(()=>{
    if(started.current)return;started.current=true;
    start().then(u=>changed(u.token,u.profile,u.guest)).catch(()=>setError("Could not connect to Genie. Check that the API is running."));
  },[]);
  useEffect(()=>{
    if(!user)return;
    let active=true;
    Promise.all([get<CartData>("cart",token),get<OrderData[]>("orders",token)]).then(([c,o])=>{
      if(active){setCart(c);setOrder(o[0]??null)}
    }).catch(()=>{if(active)setError("Could not refresh your cart. Please reload.")});
    return ()=>{active=false}
  },[user,token]);
  useEffect(()=>{
    if(!order||["DELIVERED","CANCELLED"].includes(order.status))return;
    let active=true;
    const timer=setInterval(()=>get<OrderData>("orders/"+order.order_id,token).then(o=>{if(active)setOrder(o)}).catch(()=>{}),5000);
    return ()=>{active=false;clearInterval(timer)}
  },[order,token]);
  useEffect(()=>{const el=thread.current;if(el)el.scrollTop=el.scrollHeight},[turns]);
  async function send(text:string,visible=text){
    if(sending.current||!token||!text.trim())return;
    sending.current=true;setBusy(true);setError("");setDrawer(false);setQuestion("");
    let t:Turn={question:visible,answer:"",steps:[]};
    const update=()=>setTurns([...turns,t]);
    update();
    try{
      const r=await fetch("/api/chat",{method:"POST",headers:headers(token),body:JSON.stringify({text:text.trim()})});
      if(!r.ok||!r.body)throw Error();
      const reader=r.body.pipeThrough(new TextDecoderStream()).getReader();
      let data="",completed=false;
      for(;;){
        const {value,done}=await reader.read();if(done)break;
        data+=value;
        const lines=data.split("\n");data=lines.pop()??"";
        for(const line of lines){
          if(!line.trim())continue;
          const event=JSON.parse(line);
          if(event.type==="tool")t={...t,steps:[...t.steps,event]};
          if(event.type==="delta")t={...t,answer:t.answer+event.text};
          if(event.type==="error"){t={...t,answer:event.text};completed=true}
          if(event.type==="done"){completed=true;t={...t,pending:event.pending}}
          update();
        }
      }
      if(!completed)throw Error();
    }catch{
      t={...t,pending:false,answer:"Connection interrupted. Check your cart and orders before trying again."};update();
    }finally{
      try{
        const [c,o]=await Promise.all([get<CartData>("cart",token),get<OrderData[]>("orders",token)]);
        setCart(c);setOrder(o[0]??null);
      }catch{setError("Could not refresh the cart. Please reload.")}
      sending.current=false;setBusy(false);
    }
  }
  const disabled=busy||!user;
  return <div className="frame">
    <header className="top">
      <div className="brand"><Genie size={40}/><span>Twiggy <em>Genie</em></span></div>
      <button className="location" disabled={disabled} onClick={()=>setAccount(true)}><MapPin size={17}/>{user?.profile.city??"Bengaluru"}<ChevronDown size={14}/></button>
      <div className="spacer"/>
      <button className="prefs" disabled={disabled} onClick={()=>setAccount(true)}><SlidersHorizontal size={17}/><span>Preferences</span></button>
      <button className="profile" aria-label="Account and sign in" disabled={disabled} onClick={()=>setAccount(true)}><CircleUserRound size={23}/></button>
      <button className="mobileBag" aria-label="Open cart" onClick={()=>setDrawer(true)}><ShoppingBag size={21}/>{cart?.items.length||""}</button>
    </header>
    <main className="conversation">
      <div className="scroll" ref={thread}>
        {!turns.length?<section className="intro">
          <Genie size={82}/>
          <h1>What are you <i>craving?</i></h1>
          <p>Tell me what you’re in the mood for, and I’ll find it nearby.</p>
          <div className="cards">{cards.map(([title,q],i)=><button disabled={disabled} key={title} onClick={()=>send(q)}>
            <span className={"photo dish"+i}/><span className="foodTitle">{title}<ArrowUpRight size={16}/></span>
          </button>)}</div>
          <div className="prompts">{prompts.map(({label,query,icon:Icon})=><button key={label} disabled={disabled} onClick={()=>send(query)}><Icon size={16}/>{label}</button>)}</div>
        </section>:<section className="messages" aria-live="polite">
          {turns.map((t,i)=>{
            const last=i===turns.length-1;
            return <article key={i}>
              <p className="ask">{t.question}</p>
              <div className="bot"><Genie size={36}/><div>
              <strong>Genie</strong>
              {!!t.steps.length&&<details><summary><Activity size={14}/> {t.steps.length} tool {t.steps.length===1?"call":"calls"} <ChevronDown size={13}/></summary>
              {t.steps.map((s,j)=><div key={j} className="step">{s.ok?<Check size={13}/>:<TriangleAlert size={13}/>}{s.tool.replaceAll("_"," ")} · {s.ms} ms</div>)}</details>}
              {!t.answer&&<p className="thinking">Checking…</p>}
              {t.answer.split("\n").map((line,j)=>{
                const n=line.match(/^(\d)\. (.+)/);
                return n&&t.answer.includes("Say select")?<button className="choice" disabled={!last||busy} key={j} onClick={()=>send("select "+n[1],"Select "+n[2].split(" · ")[0])}>{line}<ArrowUpRight size={16}/></button>:<div key={j}>{line}</div>
              })}
              {last&&t.pending&&!busy&&<div className="confirm"><button onClick={()=>send("yes")}>Yes, confirm</button><button onClick={()=>send("no")}>No thanks</button></div>}
              </div></div>
            </article>
          })}
        </section>}
      </div>
      <div className="bottom">
        {error&&<div role="alert">{error} <button onClick={()=>location.reload()}>Retry</button></div>}
        <form onSubmit={e=>{e.preventDefault();send(question)}}>
          <input aria-label="Message Genie" maxLength={500} placeholder="Ask Genie for a dish, cuisine or budget…" value={question} onChange={e=>setQuestion(e.target.value)}/>
          <button aria-label="Send message" disabled={disabled||!question.trim()}><ArrowUp size={23}/></button>
        </form>
        <small>Simulated orders only · No real payments</small>
      </div>
    </main>
    {drawer&&<button className="shade" aria-label="Close cart" onClick={()=>setDrawer(false)}/>}
    <div className={"side"+(drawer?" open":"")}>
      <button className="closeCart" aria-label="Close cart" onClick={()=>setDrawer(false)}><X size={20}/></button>
      <Cart cart={cart} order={order} busy={disabled} send={send} edit={(id,n)=>send("set "+id+" to "+n,(n?"Set quantity to "+n+" for ":"Remove ")+cart?.items.find(i=>i.dish_id===id)?.name)}/>
    </div>
    {account&&user&&<Account {...user} changed={changed} close={()=>setAccount(false)}/>}
  </div>
}
