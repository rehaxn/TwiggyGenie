"use client";

import {
  ArrowRight, Clock3, Minus, PackageCheck, Plus, ShieldCheck,
  ShoppingBag, Trash2, XCircle,
} from "lucide-react";
import styles from "./cart.module.css";

type Item = {
  dish_id: string;
  name: string;
  quantity: number;
  price: number;
  allergens: string[];
};

export type CartData = {
  items: Item[];
  total: number;
  restaurant_id: string | null;
  eta: number | null;
  approximate: boolean;
  blocked_reason?: string | null;
};

const stages = [
  ["PLACED", "Order placed"],
  ["ACCEPTED", "Restaurant accepted"],
  ["PREPARING", "Preparing your food"],
  ["OUT_FOR_DELIVERY", "Out for delivery"],
  ["DELIVERED", "Delivered"],
] as const;

export type OrderData = CartData & {
  order_id: string;
  created_at: number;
  status: (typeof stages)[number][0] | "CANCELLED";
  address?: string | null;
  city: string;
};

type Props = {
  cart: CartData | null;
  order: OrderData | null;
  busy: boolean;
  send: (text: string) => void;
  edit: (id: string, quantity: number) => void;
};

const money = new Intl.NumberFormat("en-IN", {
  style: "currency", currency: "INR", maximumFractionDigits: 0,
}).format;

function EmptyBag() {
  return (
    <svg viewBox="0 0 196 160" width="176" height="144" aria-hidden="true">
      <circle cx="99" cy="79" r="63" fill="#fff3e9" />
      <ellipse cx="100" cy="133" rx="51" ry="5" fill="#f7ddc8" />
      <g strokeLinecap="round" strokeLinejoin="round" strokeWidth="2.2">
        <g stroke="#473b32">
          <path d="M89 62c-2-21 4-32 14-32 12 0 15 14 15 25" fill="none" />
          <path d="M62 61l16-10 56 4 6 68-21 10-61-6Z" fill="#ffd1b1" />
          <path d="m62 61 57 4 15-10-56-4Z" fill="#ffad75" />
          <path d="m119 65 1 68 9-15 11 5m-11-5-2-51" fill="none" stroke="#ce612d" strokeWidth="1.6" />
          <path d="M62 61l57 4 1 68-62-6Z" fill="#fffdf8" />
          <path d="M77 72c-1-21 4-33 14-33 11 0 15 12 14 35" fill="none" />
          <path d="M77 72h.1m28 2h.1" strokeWidth="5" />
        </g>
        <g stroke="#e95121" fill="none">
          <path d="M77 101q10 15 24 2M82 94v3m14-2v3" strokeWidth="3.4" />
          <path d="M51 27v12m-6-6h12m99 54v10m-5-5h10M35 99l6-3m-4 11 4 1" />
          <circle cx="30" cy="69" r="3" fill="#ffbf8c" stroke="none" />
          <circle cx="151" cy="43" r="8" fill="#ff9666" />
        </g>
        <g stroke="#597140" fill="#d2e3a8">
          <path d="m145 36 5 2 5-3m-5 3-1-7" fill="none" />
          <path d="M65 40q-14 0-14-15 15 1 14 15Z" transform="translate(43 -17) rotate(-12 65 40)" />
          <path d="M144 123q4-17 22-13-3 17-22 13Z" />
          <path d="m141 126 15-10" fill="none" />
        </g>
      </g>
    </svg>
  );
}

function Tracking({ order, busy, send }: Pick<Props, "order" | "busy" | "send">) {
  if (!order) return null;
  const index = stages.findIndex(([status]) => status === order.status);
  const cancelled = order.status === "CANCELLED";
  const Icon = cancelled ? XCircle : PackageCheck;
  return (
    <section className={styles.tracking} aria-label="Order tracking">
      <div className={styles.line}>
        <strong className={styles.status} role="status">
          <Icon size={18} /> {cancelled ? "Order cancelled" : stages[index]?.[1]}
        </strong>
        <strong>{money(order.total)}</strong>
      </div>
      <p>{order.items.map(i => i.quantity + " × " + i.name).join(", ")}</p>
      {!cancelled && (
        <ol className={styles.progress} aria-label="Delivery progress">
          {stages.map(([status, label], i) => (
            <li key={status} aria-label={label} title={label} aria-current={i === index ? "step" : undefined}
                className={i <= index ? styles.reached : undefined} />
          ))}
        </ol>
      )}
      <div className={styles.line}>
        <small>Order #{order.order_id.slice(0, 8)}</small>
        {index >= 0 && index <= 1 && (
          <button disabled={busy} onClick={() => send("cancel order " + order.order_id)}>Cancel order</button>
        )}
      </div>
    </section>
  );
}

export default function Cart({ cart, order, busy, send, edit }: Props) {
  const count = cart?.items.reduce((sum, item) => sum + item.quantity, 0) ?? 0;
  return (
    <aside className={styles.cart} aria-label="Your cart">
      <header className={styles.heading}>
        <ShoppingBag size={21} strokeWidth={1.9} />
        <h2>Your cart</h2>
        <span aria-live="polite">{count}</span>
      </header>
      <div className={styles.body}>
        <Tracking order={order} busy={busy} send={send} />
        {cart && count > 0 ? (
          <>
            <ul className={styles.items}>
              {cart.items.map(item => (
                <li key={item.dish_id}>
                  <div className={styles.line}>
                    <strong>{item.name}</strong>
                    <strong>{money(item.price * item.quantity)}</strong>
                  </div>
                  {item.allergens.length > 0 && (
                    <small>Contains {item.allergens.map(a => a.replaceAll("_", " ")).join(", ")}</small>
                  )}
                  <div className={styles.line}>
                    <small>{money(item.price)} each</small>
                    <div className={styles.stepper}>
                      <button disabled={busy} aria-label={(item.quantity === 1 ? "Remove " : "Decrease ") + item.name}
                              onClick={() => edit(item.dish_id, item.quantity - 1)}>
                        {item.quantity === 1 ? <Trash2 size={14} /> : <Minus size={14} />}
                      </button>
                      {item.quantity}
                      <button disabled={busy || item.quantity >= 1000} aria-label={"Increase " + item.name}
                              onClick={() => edit(item.dish_id, item.quantity + 1)}><Plus size={14} /></button>
                    </div>
                  </div>
                </li>
              ))}
            </ul>
            <div className={styles.summary}>
              {cart.blocked_reason && <p role="alert">{cart.blocked_reason}</p>}
              {cart.eta != null && (
                <div className={styles.eta}>
                  <Clock3 size={15} /> About {cart.eta} min{cart.approximate && " · City estimate"}
                </div>
              )}
              <div className={styles.line}><strong>Subtotal</strong><strong>{money(cart.total)}</strong></div>
              <small>Excludes fees</small>
              <button className={styles.review} disabled={busy || !!cart.blocked_reason}
                      onClick={() => send("preview")}>Review order <ArrowRight size={17} /></button>
            </div>
          </>
        ) : (
          <div className={styles.empty}>
            <EmptyBag />
            <h3>Your cart is empty</h3>
            <p>Add a dish from the chat and it’ll appear here.</p>
          </div>
        )}
      </div>
      <footer className={styles.notice}>
        <ShieldCheck size={18} />
        <p>We check your dietary preferences. Confirm allergies with the restaurant.</p>
      </footer>
    </aside>
  );
}
