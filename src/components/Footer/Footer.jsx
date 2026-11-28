import styles from "./Footer.module.css";

function Footer() {
  return (
    <footer className={styles.footer}>
      <div className={styles.inner}>
        <strong>Sushi Lab</strong>
        <span>Ош · Ежедневно: 10:00–23:00</span>
      </div>
    </footer>
  );
}

export default Footer;
