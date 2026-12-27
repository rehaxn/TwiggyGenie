import "@fontsource-variable/dm-sans";
import "@fontsource-variable/fraunces";
import "@fontsource-variable/fraunces/wght-italic.css";
import "./global.css";

export const metadata = {title:"Twiggy Genie · Food assistant", description:"Find a dish, adjust your cart and follow your simulated order."};

export default function Layout({children}:{children: React.ReactNode}) {
  return <html lang="en"><body>{children}</body></html>
}
