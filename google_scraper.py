import time
import os
import pandas as pd
import streamlit as st
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException, WebDriverException
import threading
from queue import Queue
from io import BytesIO

def get_optimized_driver():
    """Create optimized Chrome driver for faster performance"""
    options = Options()
    options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")
    options.add_argument("--disable-web-security")
    options.add_argument("--disable-features=VizDisplayCompositor")
    options.add_argument("--disable-extensions")
    options.add_argument("--disable-plugins")
    options.add_argument("--disable-images")  # Don't load images for speed
    options.add_argument("--window-size=1920,1080")
    options.add_argument(
        "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
    options.add_argument("--page-load-strategy=eager")
    try:
        driver = webdriver.Chrome(options=options)
        driver.set_page_load_timeout(30)
        driver.implicitly_wait(2)
        return driver
    except Exception as e:
        st.error(f"Failed to initialize Chrome driver: {str(e)}")
        return None

def extract_business_info(driver, listing, retries=3):
    """Extract business information with more retry logic for slow connections"""
    for attempt in range(retries):
        try:
            driver.execute_script("arguments[0].click();", listing)
            WebDriverWait(driver, 8).until(
                EC.any_of(
                    EC.presence_of_element_located((By.XPATH, "//h1")),
                    EC.presence_of_element_located((By.XPATH, "//div[@role='main']//h1"))
                )
            )
            time.sleep(0.5)  

            name = "N/A"
            name_selectors = [
                "//h1[contains(@class, 'DUwDvf')]",
                "//h1",
                "//div[@role='main']//h1",
                "//span[contains(@class, 'qBF1Pd')]"
            ]
            for selector in name_selectors:
                try:
                    name_element = driver.find_element(By.XPATH, selector)
                    name = name_element.text.strip()
                    if name and name != "N/A":
                        break
                except:
                    continue

            if name == "N/A":
                name = listing.get_attribute("aria-label") or "N/A"

            phone = "N/A"
            phone_selectors = [
                "//button[contains(@aria-label, 'Phone:')]",
                "//button[contains(@data-value, 'Phone')]",
                "//a[contains(@href, 'tel:')]",
                "//span[contains(text(), '+') and contains(text(), '-')]"
            ]
            for selector in phone_selectors:
                try:
                    phone_element = driver.find_element(By.XPATH, selector)
                    phone = phone_element.text.strip()
                    if phone and phone != "N/A":
                        break
                except:
                    continue

            address = "N/A"
            address_selectors = [
                "//button[contains(@aria-label, 'Address:')]",
                "//button[contains(@data-value, 'Address')]",
                "//div[contains(@class, 'Io6YTe')]",
                "//span[contains(@class, 'LrzXr')]"
            ]
            for selector in address_selectors:
                try:
                    address_element = driver.find_element(By.XPATH, selector)
                    address = address_element.text.strip()
                    if address and address != "N/A":
                        break
                except:
                    continue

            website = "N/A"
            website_selectors = [
                "//a[contains(@aria-label, 'Website:')]",
                "//a[contains(@data-value, 'Website')]",
                "//a[contains(@href, 'http') and not contains(@href, 'google')]"
            ]
            for selector in website_selectors:
                try:
                    website_element = driver.find_element(By.XPATH, selector)
                    website = website_element.get_attribute("href")
                    if website and "google" not in website:
                        break
                except:
                    continue

            rating = "N/A"
            try:
                rating_element = driver.find_element(By.XPATH, "//span[contains(@aria-label, 'stars')]")
                rating = rating_element.get_attribute("aria-label")
            except:
                pass

            return {
                "Name": name,
                "Phone": phone,
                "Address": address,
                "Website": website,
                "Rating": rating
            }
        except Exception as e:
            if attempt == retries - 1:
                try:
                    name = listing.get_attribute("aria-label") or "N/A"
                    return {"Name": name, "Phone": "N/A", "Address": "N/A", "Website": "N/A", "Rating": "N/A"}
                except:
                    return None
            time.sleep(0.5) 
    return None

def scrape_google_maps_fast(query, max_results=50, progress_callback=None, results_callback=None):
    """Fast Google Maps scraper with real-time results"""
    driver = get_optimized_driver()
    if not driver:
        return pd.DataFrame()

    try:
        driver.get("https://www.google.com/maps/?hl=en")
        search_box = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.ID, "searchboxinput"))
        )
        search_box.clear()
        search_box.send_keys(query)
        search_box.send_keys(Keys.RETURN)

        try:
            WebDriverWait(driver, 15).until(
                EC.presence_of_element_located((By.XPATH, "//a[contains(@href, '/maps/place')]"))
            )
        except TimeoutException:
            st.warning("⚠️ No results found for this query.")
            driver.quit()
            return pd.DataFrame()

        results = []
        processed_urls = set()
        consecutive_failures = 0
        max_consecutive_failures = 5

        sidebar = None
        sidebar_selectors = [
            "//div[contains(@aria-label, 'Results for')]",
            "//div[contains(@role, 'feed')]",
            "//div[contains(@class, 'siAUzd')]"
        ]
        for selector in sidebar_selectors:
            try:
                sidebar = driver.find_element(By.XPATH, selector)
                break
            except:
                continue

        scroll_attempts = 0
        max_scroll_attempts = 20

        while len(results) < max_results and scroll_attempts < max_scroll_attempts:
            listings = driver.find_elements(By.XPATH, "//a[contains(@href, '/maps/place')]")
            
            if not listings:
                scroll_attempts += 1
                if sidebar:
                    driver.execute_script("arguments[0].scrollTop += 500", sidebar)
                else:
                    driver.find_element(By.TAG_NAME, "body").send_keys(Keys.PAGE_DOWN)
                time.sleep(1)
                continue

            new_listings_found = False
            for listing in listings:
                if len(results) >= max_results:
                    break

                href = listing.get_attribute("href")
                if not href or href in processed_urls:
                    continue

                processed_urls.add(href)
                new_listings_found = True

                business_info = extract_business_info(driver, listing)
                if business_info and business_info["Name"] != "N/A":
                    if not any(existing["Name"].lower() == business_info["Name"].lower() 
                             for existing in results):
                        results.append(business_info)
                        consecutive_failures = 0

                        if results_callback:
                            results_callback(pd.DataFrame(results))
                        if progress_callback:
                            progress_callback(len(results), max_results)
                        time.sleep(0.1)
                else:
                    consecutive_failures += 1

                if consecutive_failures >= max_consecutive_failures:
                    st.info(f"🔍 Reached end of available results. Found {len(results)} businesses.")
                    break

            if not new_listings_found:
                scroll_attempts += 1
                if sidebar:
                    driver.execute_script("arguments[0].scrollTop += 800", sidebar)
                else:
                    driver.find_element(By.TAG_NAME, "body").send_keys(Keys.PAGE_DOWN)
                time.sleep(1.5)
            else:
                scroll_attempts = 0 

        if scroll_attempts >= max_scroll_attempts:
            st.info(f"🔍 Exhausted all available results. Found {len(results)} businesses total.")

    except Exception as e:
        st.error(f"❌ Scraping error: {str(e)}")
    finally:
        driver.quit()

    return pd.DataFrame(results)

# Streamlit App Configuration
st.set_page_config(page_title="⚡ Fast Google Maps Scraper", layout="wide")

st.markdown("""
<style>
    .main-header {
        text-align: center;
        color: #1f77b4;
        font-size: 2.5em;
        margin-bottom: 0.5em;
    }
    .metric-container {
        background: linear-gradient(90deg, #667eea 0%, #764ba2 100%);
        padding: 1rem;
        border-radius: 10px;
        color: white;
        text-align: center;
        margin: 1rem 0;
    }
    .stProgress > div > div > div > div {
        background: linear-gradient(90deg, #00d4aa 0%, #00b4d8 100%);
    }
</style>
""", unsafe_allow_html=True)

st.markdown('<h1 class="main-header">⚡ Ultra-Fast Google Maps Scraper</h1>', unsafe_allow_html=True)

# Initialize session stateee
if 'live_results' not in st.session_state:
    st.session_state.live_results = pd.DataFrame()
if 'final_results' not in st.session_state:
    st.session_state.final_results = pd.DataFrame()
if 'is_scraping' not in st.session_state:
    st.session_state.is_scraping = False

col1, col2 = st.columns([1, 2])

with col1:
    st.markdown("### 🔧 Configuration")
    query = st.text_input("🔎 Search Query:", placeholder="e.g., Restaurants in Karachi")
    max_results = st.number_input("📊 Max Results", min_value=10, max_value=500, value=100, step=10)
    
    with st.expander("⚙️ Advanced Options"):
        show_rating = st.checkbox("Include ratings", value=True)
        delay_between_requests = st.slider("Delay (seconds)", 0.1, 2.0, 0.2, 0.1)

with col2:
    st.markdown("### 📊 Live Results")
    results_placeholder = st.empty()
    
    metric_col1, metric_col2, metric_col3 = st.columns(3)
    with metric_col1:
        found_metric = st.empty()
    with metric_col2:
        progress_metric = st.empty()
    with metric_col3:
        speed_metric = st.empty()

progress_container = st.container()
with progress_container:
    progress_bar = st.progress(0)
    status_text = st.empty()

final_results_container = st.container()

def update_live_results(df):
    """Update the live results display"""
    st.session_state.live_results = df
    with results_placeholder.container():
        if not df.empty:
            st.dataframe(
                df, 
                use_container_width=True,
                height=400,
                hide_index=True
            )

def update_progress_metrics(done, total, start_time):
    """Update progress metrics in real-time"""
    elapsed = time.time() - start_time
    rate = done / elapsed if elapsed > 0 else 0
    
    found_metric.metric("📍 Found", done)
    progress_metric.metric("📈 Progress", f"{(done/total)*100:.1f}%")
    speed_metric.metric("⚡ Rate", f"{rate:.1f}/sec")
    
    progress_bar.progress(min(done / total, 1.0))
    
    if done < total:
        eta = (total - done) / rate if rate > 0 else 0
        status_text.success(f"✅ Scraped {done}/{total} results | ETA: {eta:.0f}s")
    else:
        status_text.success(f"🎉 Completed! Found {done} results in {elapsed:.1f}s")

def enhanced_scrape_google_maps(query, max_results=50, show_rating=True, delay=0.2):
    """Enhanced scraper with real-time updates and better error handling"""
    driver = get_optimized_driver()
    if not driver:
        return pd.DataFrame()
    
    start_time = time.time()
    results = []
    processed_urls = set()
    processed_names = set() 
    
    try:
        driver.get("https://www.google.com/maps")
        search_box = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.ID, "searchboxinput"))
        )
        search_box.clear()
        search_box.send_keys(query)
        search_box.send_keys(Keys.RETURN)
        
        try:
            WebDriverWait(driver, 15).until(
                EC.presence_of_element_located((By.XPATH, "//a[contains(@href, '/maps/place')]"))
            )
        except TimeoutException:
            st.warning("⚠️ No results found. Try a different search query.")
            return pd.DataFrame()
        
        sidebar = None
        try:
            sidebar = WebDriverWait(driver, 5).until(
                EC.presence_of_element_located((By.XPATH, "//div[contains(@role, 'feed') or contains(@aria-label, 'Results')]"))
            )
        except:
            pass
        
        no_new_results_count = 0
        max_no_new_results = 8  
        last_results_count = 0
        
        while len(results) < max_results:
            listings = driver.find_elements(By.XPATH, "//a[contains(@href, '/maps/place')]")
            
            if not listings:
                if sidebar:
                    driver.execute_script("arguments[0].scrollTop += 600", sidebar)
                else:
                    driver.execute_script("window.scrollBy(0, 600)")
                time.sleep(2)
                continue
            
            new_results_this_batch = 0
            for listing in listings:
                if len(results) >= max_results:
                    break
                
                href = listing.get_attribute("href")
                if not href or href in processed_urls:
                    continue
                
                processed_urls.add(href)
                
                quick_name = listing.get_attribute("aria-label") or ""
                clean_name = quick_name.lower().strip()
                if clean_name and clean_name in processed_names:
                    continue
                
                business_info = extract_business_info(driver, listing, retries=1)
                if business_info and business_info["Name"] != "N/A":
                    final_name = business_info["Name"].lower().strip()
                    if final_name not in processed_names:
                        processed_names.add(final_name)
                        if not show_rating:
                            business_info.pop("Rating", None)
                        results.append(business_info)
                        new_results_this_batch += 1
                        
                        current_df = pd.DataFrame(results)
                        update_live_results(current_df)
                        update_progress_metrics(len(results), max_results, start_time)
                        time.sleep(delay)
            
            if len(results) == last_results_count:
                no_new_results_count += 1
                status_text.info(f"🔄 Loading more results... (attempt {no_new_results_count}/8)")
            else:
                no_new_results_count = 0  
                last_results_count = len(results)
            
            if no_new_results_count >= max_no_new_results:
                final_count = len(results)
                st.info(f"🔍 No more results available. Successfully found {final_count} unique businesses.")
                break
            
            if sidebar:
                driver.execute_script("arguments[0].scrollTop += 800", sidebar)
            else:
                driver.execute_script("window.scrollBy(0, 800)")
            time.sleep(2.5) 
            
            if len(processed_urls) > 120:
                st.info(f"🔍 Reached Google's result limit. Found {len(results)} businesses.")
                break
                
    except WebDriverException as e:
        st.error(f"❌ Browser error: {str(e)}")
    except Exception as e:
        st.error(f"❌ Unexpected error: {str(e)}")
    finally:
        driver.quit()
    
    final_df = pd.DataFrame(results)
    elapsed = time.time() - start_time
    
    if len(results) > 0:
        status_text.success(f"🎉 Scraping completed! Found {len(results)} results in {elapsed:.1f} seconds")
    
    return final_df

# Main app buttons
col_btn1, col_btn2 = st.columns([2, 1])
with col_btn1:
    start_scraping = st.button("🚀 Start Ultra-Fast Scraping", type="primary")
with col_btn2:
    if st.button("🗑️ Clear Results"):
        st.session_state.final_results = pd.DataFrame()
        st.session_state.live_results = pd.DataFrame()
        st.rerun()

if start_scraping:
    if not query:
        st.error("❌ Please enter a search query first!")
    else:
        # Clear previous results and start new search
        st.session_state.final_results = pd.DataFrame()
        st.session_state.is_scraping = True
        st.session_state.live_results = pd.DataFrame()
        
        results_placeholder.empty()
        found_metric.empty()
        progress_metric.empty()
        speed_metric.empty()
        
        with st.spinner("🔄 Initializing scraper..."):
            final_df = enhanced_scrape_google_maps(
                query=query,
                max_results=max_results,
                show_rating=show_rating,
                delay=delay_between_requests
            )
        
        st.session_state.is_scraping = False
        
        if not final_df.empty:
            # Store results in session state for persistence
            st.session_state.final_results = final_df
        else:
            st.warning("⚠️ No results found. Try adjusting your search query.")

# Always display final results if available (FIXED: Table persistence)
if not st.session_state.final_results.empty:
    with final_results_container:
        st.markdown("### 📋 Final Results")
        st.dataframe(st.session_state.final_results, use_container_width=True, hide_index=True)
        
        col1, col2 = st.columns(2)
        with col1:
            # FIXED: Proper UTF-8 encoding for Arabic and international characters
            csv = st.session_state.final_results.to_csv(index=False, encoding='utf-8-sig')
            st.download_button(
                label="📥 Download CSV",
                data=csv.encode('utf-8-sig'),
                file_name=f"{query.replace(' ', '_')}_leads.csv" if query else "google_maps_results.csv",
                mime="text/csv; charset=utf-8",
                type="primary"
            )
        
        with col2:
            try:
                excel_buffer = BytesIO()
                with pd.ExcelWriter(excel_buffer, engine='openpyxl') as writer:
                    st.session_state.final_results.to_excel(writer, sheet_name='Google Maps Results', index=False)
                st.download_button(
                    label="📊 Download Excel",
                    data=excel_buffer.getvalue(),
                    file_name=f"{query.replace(' ', '_')}_leads.xlsx" if query else "google_maps_results.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                )
            except ImportError:
                st.info("📊 Excel export requires 'openpyxl'. Install with: pip install openpyxl")

# Display live results during scraping
if st.session_state.is_scraping and not st.session_state.live_results.empty:
    update_live_results(st.session_state.live_results)