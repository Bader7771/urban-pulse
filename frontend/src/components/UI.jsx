import {Info,ArrowUpRight,LoaderCircle} from 'lucide-react';
export const STATUS_LABELS={observed:'Observed',derived:'Derived',predicted:'Predicted',synthetic:'Synthetic',unavailable:'Unavailable',context:'Geographic context',inspected:'Inspected only',error:'Processing error'};
export function DataBadge({status='unavailable',children}){return <span className={'data-badge status-'+status}><i/>{children||STATUS_LABELS[status]||status}</span>}
export function EmptyState({title='No data connected',children,action}){return <div className="empty-state"><span className="empty-icon"><Info size={22}/></span><h3>{title}</h3><p>{children}</p>{action}</div>}
export function Loading({children='Loading workspace…'}){return <div className="loading-state" role="status"><LoaderCircle className="spin" size={19}/>{children}</div>}
export function Panel({title,subtitle,action,children,className=''}){return <section className={'panel '+className}><div className="panel-heading"><div><h2>{title}</h2>{subtitle&&<p>{subtitle}</p>}</div>{action}</div>{children}</section>}
export function SourceNote({children}){return <div className="source-note"><Info size={13}/><span>{children}</span></div>}
export function DocLink({href,children}){return <a href={href} target="_blank" rel="noreferrer">{children}<ArrowUpRight size={13}/></a>}
