import styles from "./Footer.module.css";

function Footer() {
  return (
    <footer className={styles.footer} id="contacts">
      <div className={styles.inner}>
        <div>
          <strong>Sushi Lab</strong>
          <p>Свежие роллы и сеты с доставкой.</p>
        </div>
        <div className={styles.meta}>
          <span>Доставка только по г. Ош</span>
          <span>Примерное время доставки: 40–50 минут</span>
          <span>Оплата наличными при получении</span>
          <span>Ежедневно: 10:00–23:00</span>
          <span>WhatsApp для связи: +996 553 175 217</span>
        </div>
      </div>
    </footer>
  );
}

export default Footer;
