import {NextRequest,NextResponse} from "next/server";
import QR from "qrcode";
import {activeOrganizationId,currentUser} from "@/lib/server";
import {exchange} from "@/lib/av";

export async function POST(req:NextRequest){
 const origin=req.nextUrl.origin;
 const deny=()=>new Response(null,{status:403});
 if(!origin.startsWith("https://") || req.headers.get("origin")!==origin ||
   req.headers.get("content-type")!=="application/json" || Number(req.headers.get("content-length"))>65536)return deny();
 try {
   const b=await req.json();
   if(!b || Object.values(b).some(v=>typeof v!=="string" || v.length>48000))return deny();
   let owner:[string,string]|undefined;
   if(b.side==="desk"){
     const me=await currentUser();
     const org=await activeOrganizationId(me);
     if(!org || org!==b.org || me.mfaRequiredForAdmins && me.aal!=="aal2" ||
       !me.memberships.some(m=>m.organizationId===org && m.status==="active" && m.organizationStatus==="active"))return deny();
     owner=[org,me.userId];
   }
   const result=await exchange(b,req.cookies.get("__Host-av")?.value||"",owner);
   if(!result)return deny();
   const {secret,invite,...data}=result;
   const link=invite?origin+"/mobile/index.html#"+invite:undefined;
   const res=NextResponse.json({...data,link,qr:link?await QR.toDataURL(link):undefined},{headers:{"Cache-Control":"no-store"}});
   if(secret)res.cookies.set("__Host-av",secret,{secure:true,httpOnly:true,sameSite:"strict",path:"/",maxAge:30*86400});
   return res;
 }catch{return new Response(null,{status:503})}
}