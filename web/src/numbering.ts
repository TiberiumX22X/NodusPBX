import type { DirectionRow, ExceptionRow, ProfileRow } from './api';
export interface ProfileDetails extends ProfileRow {
  assigned_extensions: {id:number;number:string;name:string}[];
  assigned_groups: {id:number;name:string}[];
}
export interface NumberingState {
  directions:DirectionRow[];profiles:ProfileDetails[];exceptions:(ExceptionRow & {match_type:'prefix'|'exact'})[];
  direction_version:string;matrix_version:string;issues:{kind:string;detail:string}[];
}
export const clone = <T,>(value:T):T => JSON.parse(JSON.stringify(value));
export function moveDirection<T>(rows:T[],from:number,to:number){
  if(from<0||to<0||from>=rows.length||to>=rows.length)return rows;
  const next=[...rows], [item]=next.splice(from,1);next.splice(to,0,item!);return next;
}
export function prefixIssues(rows:{name:string;kind:string;prefixes:string[]}[]){
  const pairs=rows.filter(d=>d.kind==='prefix').flatMap(d=>d.prefixes.map(p=>({name:d.name,p})));
  const result:{kind:string;detail:string}[]=[];
  pairs.forEach((a,i)=>pairs.slice(i+1).forEach(b=>{
    if(a.p===b.p)result.push({kind:'duplicate',detail:`${a.p}: «${a.name}» и «${b.name}»`});
    else if(a.p.startsWith(b.p)||b.p.startsWith(a.p))result.push({kind:'overlap',detail:`${a.p} / ${b.p}: побеждает ${a.p.length>b.p.length?a.p:b.p}, независимо от порядка`});
  }));return result;
}
