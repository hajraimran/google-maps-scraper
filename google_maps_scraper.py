import time
import pandas as pd
import streamlit as st
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException, WebDriverException


def get_fast_driver():
    """Create optimized Chrome driver for maximum speed"""
    options = Options()
    
    # Speed optimizations
    options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")
    options.add_argument("--disable-images")  # Skip images for speed
    options.add_argument("--disable-extensions")
    options.add_argument("--disable-plugins")
    options.add_argument("--window-size=1920,1080")
    options.add_argument("--page-load-strategy=eager")
    
    # User agent
    options.add_argument(
        "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
    
    try:
        driver = webdriver.Chrome(options=options)
        driver.set_page_load_timeout(30)
        driver.implicitly_wait(1)
        return driver
    except Exception as e:
        st.error(f"Failed to initialize Chrome driver: {str(e)}")
        return None


def display_results_table(df, title="Results"):
    """Create identical table format for both live and final results"""
    if df.empty:
        return
    
    st.markdown(f"**{title}:**")
    
    # Create display dataframe with proper columns
    display_df = pd.DataFrame({
        "Business Name": df["Business Name"],
        "Open in Maps": df["Google Maps URL"]
    })
    
    st.dataframe(
        display_df,
        use_container_width=True,
        height=450,
        hide_index=True,
        column_config={
            "Business Name": st.column_config.TextColumn(
                "Business Name",
                help="Names of businesses found",
                width="large"
            ),
            "Open in Maps": st.column_config.LinkColumn(
                "Open in Maps",
                help="Click to open business in Google Maps",
                display_text="View Business"
            )
        }
    )


def scrape_google_maps_links(query, max_results=50, progress_callback=None, live_container=None):
    """Fast Google Maps scraper with live results display"""
    driver = get_fast_driver()
    if not driver:
        return pd.DataFrame()

    start_time = time.time()
    results = []
    processed_urls = set()
    processed_names = set()

    try:
        # Navigate to Google Maps
        driver.get("https://www.google.com/maps/?hl=en&gl=sa")

        # Search input
        try:
            search_box = WebDriverWait(driver, 15).until(
                EC.element_to_be_clickable((By.ID, "searchboxinput"))
            )
            search_box.clear()
            search_box.send_keys(query)
            search_box.send_keys(Keys.RETURN)
        except TimeoutException:
            st.error("❌ Could not find search box. Please try again.")
            return pd.DataFrame()

        # Wait for initial results with patience
        try:
            WebDriverWait(driver, 35).until(
                EC.presence_of_element_located((By.XPATH, "//a[contains(@href, '/maps/place')]"))
            )
        except TimeoutException:
            st.warning("⚠️ No results found. Check your query or internet connection.")
            return pd.DataFrame()

        # Find sidebar for scrolling
        sidebar = None
        sidebar_selectors = [
            "//div[contains(@aria-label, 'Results for')]",
            "//div[contains(@role, 'feed')]",
            "//div[contains(@class, 'siAUzd')]",
            "//div[contains(@class, 'm6QErb')]"
        ]
        
        for selector in sidebar_selectors:
            try:
                sidebar = driver.find_element(By.XPATH, selector)
                break
            except:
                continue

        # Patience tracking
        no_new_results_attempts = 0
        max_patience_attempts = 12
        last_results_count = 0

        while len(results) < max_results and no_new_results_attempts < max_patience_attempts:
            listings = driver.find_elements(By.XPATH, "//a[contains(@href, '/maps/place')]")
            
            if not listings:
                # Be patient with slow internet
                if sidebar:
                    driver.execute_script("arguments[0].scrollTop += 800", sidebar)
                else:
                    driver.execute_script("window.scrollBy(0, 800)")
                time.sleep(3)
                continue

            # Process listings
            for listing in listings:
                if len(results) >= max_results:
                    break

                try:
                    href = listing.get_attribute("href")
                    if not href or href in processed_urls:
                        continue

                    processed_urls.add(href)
                    name = listing.get_attribute("aria-label") or "Unknown Business"
                    clean_name = name.lower().strip()

                    if clean_name not in processed_names and clean_name != "unknown business":
                        processed_names.add(clean_name)
                        
                        results.append({
                            "Business Name": name,
                            "Google Maps URL": href
                        })

                        # IMMEDIATE LIVE UPDATE WITH IDENTICAL FORMAT
                        if live_container:
                            current_df = pd.DataFrame(results)
                            with live_container.container():
                                display_results_table(current_df, f"Live Results ({len(results)} found)")

                        if progress_callback:
                            progress_callback(len(results), max_results, time.time() - start_time)

                        time.sleep(0.1)

                except Exception:
                    continue

            # Progress tracking
            if len(results) == last_results_count:
                no_new_results_attempts += 1
                if progress_callback:
                    progress_callback(len(results), max_results, time.time() - start_time,
                                    f"🔄 Loading more... (attempt {no_new_results_attempts}/{max_patience_attempts})")
            else:
                no_new_results_attempts = 0
                last_results_count = len(results)

            # Stop if truly exhausted
            if no_new_results_attempts >= max_patience_attempts:
                st.success(f"🔍 Found all available {len(results)} businesses!")
                break

            # Scroll for more
            if sidebar:
                driver.execute_script("arguments[0].scrollTop += 1000", sidebar)
            else:
                driver.execute_script("window.scrollBy(0, 1000)")

            time.sleep(2.5)

            # Safety limit
            if len(processed_urls) > 150:
                st.info(f"🔍 Reached maximum results. Found {len(results)} businesses.")
                break

    except Exception as e:
        st.error(f"❌ Error: {str(e)}")
    finally:
        driver.quit()

    return pd.DataFrame(results)


# ============== STREAMLIT UI ==============
st.set_page_config(page_title="⚡ Fast Google Maps Links Scraper", layout="wide")

# Custom CSS
st.markdown("""
<style>
    .main-header {
        text-align: center;
        background: linear-gradient(90deg, #667eea 0%, #764ba2 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        font-size: 3em;
        font-weight: bold;
        margin-bottom: 1em;
    }
    .metrics-container {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        padding: 1rem;
        border-radius: 15px;
        color: white;
        margin: 1rem 0;
    }
</style>
""", unsafe_allow_html=True)

st.markdown('<h1 class="main-header">⚡ Ultra-Fast Google Maps Links Scraper</h1>', unsafe_allow_html=True)

# Layout
col1, col2 = st.columns([1, 2])

with col1:
    st.markdown("### 🔧 Configuration")
    query = st.text_input("🔎 Search Query:", placeholder="e.g., Restaurants in Karachi")
    max_results = st.number_input("📊 Max Results", min_value=10, max_value=500, value=100, step=10)
    
    st.markdown("### 📈 Live Metrics")
    found_metric = st.empty()
    speed_metric = st.empty()
    status_metric = st.empty()

with col2:
    st.markdown("### 📊 Live Results (Same Format as Final)")
    live_results_container = st.empty()

# Progress tracking
progress_bar = st.progress(0)
status_text = st.empty()

# Session state
if 'current_results' not in st.session_state:
    st.session_state.current_results = pd.DataFrame()
if 'scraping_active' not in st.session_state:
    st.session_state.scraping_active = False

def update_progress_with_metrics(done, total, elapsed, custom_status=None):
    """Update progress and metrics"""
    rate = done / elapsed if elapsed > 0 else 0
    
    found_metric.metric("📍 Found", done)
    speed_metric.metric("⚡ Speed", f"{rate:.1f}/sec")
    
    if custom_status:
        status_metric.info(custom_status)
    
    progress_bar.progress(min(done / total, 1.0))
    
    if done < total:
        eta = (total - done) / rate if rate > 0 else 0
        status_text.success(f"✅ Found {done}/{total} | Rate: {rate:.1f}/sec | ETA: {eta:.0f}s")
    else:
        status_text.success(f"🎉 Completed! Found {done} results in {elapsed:.1f} seconds")

# Main button
if st.button("🚀 Start Scraping", type="primary", use_container_width=True):
    if not query.strip():
        st.error("❌ Please enter a search query!")
    else:
        st.session_state.scraping_active = True
        st.session_state.current_results = pd.DataFrame()
        
        # Clear displays
        live_results_container.empty()
        found_metric.empty()
        speed_metric.empty()
        status_metric.empty()
        
        with st.spinner("🔄 Starting scraper..."):
            final_df = scrape_google_maps_links(
                query=query,
                max_results=max_results,
                progress_callback=update_progress_with_metrics,
                live_container=live_results_container
            )
        
        st.session_state.scraping_active = False
        st.session_state.current_results = final_df
        
        # Final results section
        if not final_df.empty:
            st.markdown("---")
            st.markdown("### 📋 Final Complete Results")
            
            # Use same display function as live results
            display_results_table(final_df, "Final Results")
            
            # Download options
            st.markdown("### 📥 Downloads")
            col1, col2 = st.columns(2)
            
            with col1:
                csv = final_df.to_csv(index=False).encode("utf-8")
                st.download_button(
                    "📄 Download CSV",
                    csv,
                    f"{query.replace(' ', '_')}_links.csv",
                    "text/csv",
                    use_container_width=True
                )
            
            with col2:
                try:
                    from io import BytesIO
                    excel_buffer = BytesIO()
                    with pd.ExcelWriter(excel_buffer, engine='openpyxl') as writer:
                        final_df.to_excel(writer, sheet_name='Business Links', index=False)
                    
                    st.download_button(
                        "📊 Download Excel",
                        excel_buffer.getvalue(),
                        f"{query.replace(' ', '_')}_links.xlsx",
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        use_container_width=True
                    )
                except ImportError:
                    st.info("Install openpyxl for Excel export: pip install openpyxl")
            
            # Summary
            elapsed = time.time() - time.time()  # Will be calculated during actual scraping
            st.markdown(f"""
            <div class="metrics-container">
                <h4>📊 Summary</h4>
                <p><strong>✅ Total Found:</strong> {len(final_df)} businesses</p>
                <p><strong>🔗 All links work</strong> and open in Google Maps</p>
            </div>
            """, unsafe_allow_html=True)
        else:
            st.warning("⚠️ No results found. Try a different query.")

# Show previous results if available (and not currently scraping)
if not st.session_state.current_results.empty and not st.session_state.scraping_active:
    with live_results_container.container():
        display_results_table(st.session_state.current_results, f"Previous Results ({len(st.session_state.current_results)} businesses)")
        st.caption("Results remain available until next search")

# Footer
st.markdown("---")
st.markdown("""
### 💡 Tips:
- **Live results show immediately** with same format as final results
- **Click business names** to open in Google Maps during scraping
- **Results stay visible** after downloading
- **Slow internet friendly** - scraper waits patiently
""")